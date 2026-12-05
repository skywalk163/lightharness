/*
 * dsh-jail-run — FreeBSD sandbox runner for deepseek-harness (dsh).
 *
 * SECURITY MODEL (read before touching this file):
 *   This program is installed setuid-root (mode 4755, owner root:wheel). Any
 *   local user who can execute it can therefore create FreeBSD jails. Two
 *   properties keep that privilege contained:
 *
 *   1. The command is executed INSIDE the jail as the ORIGINAL (real) caller
 *      uid/gid — never as root. The setuid bit is only used to (a) create the
 *      jail and (b) mount the read-only system view; both happen before
 *      privileges are dropped via setuid/setgid in the child.
 *
 *   2. The workspace that gets mounted read-write is validated: it must be an
 *      absolute path, resolve via realpath with no ".." components, and is the
 *      ONLY writable host directory exposed. Everything else is a read-only
 *      nullfs mount or a fresh tmpfs.
 *
 *   3. NETWORK (T-0637). The default is ON, but only through a CONTROLLED NAT
 *      path: a dedicated vnet + epair pair on the host bridge, a private
 *      address in the NAT subnet, and the host's pf nat rule. The runner
 *      refuses to start a networked jail unless pf is enabled and a nat rule
 *      covering the jail subnet is present (both are host preconditions, not
 *      changed here). This is deliberately NOT ip4=inherit: a shared-stack
 *      jail would egress as the host itself, with no per-jail identity for
 *      pf/audit. Disabling the network is an explicit opt-out via
 *      --no-network or DSH_JAIL_NETWORK=0; --network stays accepted for
 *      backwards compatibility.
 *
 *   The binary MUST be root-owned and NOT group/world writable, and live in a
 *   directory (/usr/local/sbin) that non-root users cannot rename/replace.
 *   Installation is an explicit admin action (see FREEBSD.md). There is no
 *   silent privilege escalation: without the setuid bit this program can only
 *   create jails when already root, and the harness never grants root.
 *
 * Behaviour:
 *   dsh-jail-run --workspace <hostRoot> --mode <read-only|workspace-write>
 *                [--session <id>] [--network|--no-network] -- <command...>
 *   Creates an ephemeral jail rooted at a fresh dir, mounts the host system
 *   (ro) + workspace (ro/rw) + devfs (restricted) + tmpfs /tmp, attaches,
 *   drops privileges to the caller, chdir's to the in-jail workspace
 *   (/workspace), and exec's <command>. The jail is ephemeral (persist=1 so we
 *   can clean it up; removed on normal exit). Parent unmounts + removes the
 *   jail on child exit; best-effort on signals.
 *
 * Exit codes:
 *   0-125  propagated command exit (128+signo if killed by signal)
 *   125    runner failure (validation / mount / jail creation) — matches the
 *          harness's RUNNER_FAILURE_RULES allowedExitCodes for this backend.
 *   126    usage error.
 */

#ifndef MAXPATHLEN
#define MAXPATHLEN 1024
#endif

#include <sys/param.h>
#include <sys/types.h>
#include <sys/jail.h>   /* legacy struct jail (needs MAXPATHLEN) + jail_set/attach/remove */
#include <jail.h>       /* jailparam_init/set/free + struct jailparam */
#include <sys/mount.h>
#include <sys/stat.h>
#include <fcntl.h>
#include <sys/wait.h>
#include <signal.h>

#include <errno.h>
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <unistd.h>

#define DENY_RC 125
#define USAGE_RC 126

#define JAIL_BIN "/usr/local/sbin/dsh-jail-run"
/* In-jail path the workspace is mounted at; the command's cwd lands here. */
#define IN_JAIL_WORKSPACE "/workspace"
/* Read-only system directories exposed inside the jail.
 *
 * IMPORTANT (FreeBSD nullfs gotcha): you cannot nullfs-mount one filesystem
 * onto a path that lives UNDER another nullfs mount — it fails with
 * "Resource deadlock avoided" (EDEADLK). So we must NOT mount /usr as a single
 * nullfs AND also mount /usr/local (which lives under /usr). Instead /usr is
 * left as a plain (empty) directory and we mount the specific /usr subdirs we
 * need, plus /usr/local (a separate dataset) — each as its own nullfs whose
 * mountpoint does NOT sit under another nullfs mount. None of these nest, so
 * nullfs stays happy. /usr/local is where the ports `bash` (and its libs) live. */
static const char *SYS_RO_MOUNTS[] = {
  "/bin", "/sbin", "/lib", "/libexec", "/etc",
  "/usr/bin", "/usr/sbin", "/usr/lib", "/usr/libexec",
  "/usr/share", "/usr/include", "/usr/libdata",
  "/usr/local",
  NULL
};

static volatile sig_atomic_t g_child = 0;
static char *g_root = NULL;
static char *g_jailname = NULL;
static int g_jid = -1;

/* Controlled-NAT state (T-0637). Populated before jail creation; torn down in
 * cleanup(). Empty g_epair_host means "no epair was created". */
#define NET_SUBNET_DEFAULT  "10.0.10.0/24"
#define NET_GATEWAY_DEFAULT "10.0.10.1"
#define NET_BRIDGE_DEFAULT  "bridge0"
static char g_epair_host[64] = {0};   /* host side: epairNa */
static char g_epair_jail[64] = {0};   /* jail side: epairNb (moved into vnet) */
static char g_jail_ip[64] = {0};      /* x.x.x.y/24 assigned inside the vnet */
static const char *g_net_subnet = NET_SUBNET_DEFAULT;
static const char *g_net_gateway = NET_GATEWAY_DEFAULT;
static const char *g_net_bridge = NET_BRIDGE_DEFAULT;

static void cleanup(void);  /* forward decl (used by runner_fail) */
static void mkdirp(const char *path);  /* forward decl (used by do_mount) */
static void runner_fail(const char *fmt, ...);  /* forward decl (used by NAT check) */

/* Only [A-Za-z0-9._-] pass; this is the shell/argv injection guard for values
 * that may come from the environment (bridge name, address, subnet). */
static int safe_token(const char *s, const char *extra) {
  if (s == NULL || *s == '\0') return 0;
  for (const unsigned char *p = (const unsigned char *)s; *p; p++) {
    if ((*p >= 'a' && *p <= 'z') || (*p >= 'A' && *p <= 'Z') ||
        (*p >= '0' && *p <= '9') || *p == '.' || *p == '_' || *p == '-' ||
        (extra != NULL && strchr(extra, *p) != NULL))
      continue;
    return 0;
  }
  return 1;
}

/* Run argv (no shell) and return its exit code, or -1 on spawn failure.
 * Used for the handful of root-only network operations. */
static int run_argv(char *const argv[]) {
  pid_t p = fork();
  if (p == 0) {
    execv(argv[0], argv);
    _exit(127);
  }
  if (p < 0) return -1;
  int st = 0;
  while (waitpid(p, &st, 0) < 0 && errno == EINTR) { /* retry */ }
  if (WIFEXITED(st)) return WEXITSTATUS(st);
  return -1;
}

/* Run argv, capture stdout into out (NUL-terminated), return exit code. */
static int capture_argv(char *const argv[], char *out, size_t n) {
  int fds[2];
  if (n == 0) return -1;
  out[0] = '\0';
  if (pipe(fds) != 0) return -1;
  pid_t p = fork();
  if (p == 0) {
    close(fds[0]);
    dup2(fds[1], STDOUT_FILENO);
    close(fds[1]);
    execv(argv[0], argv);
    _exit(127);
  }
  close(fds[1]);
  if (p < 0) { close(fds[0]); return -1; }
  size_t used = 0;
  ssize_t r;
  while ((r = read(fds[0], out + used, n - 1 - used)) > 0) {
    used += (size_t)r;
    if (used >= n - 1) break;
  }
  out[used] = '\0';
  close(fds[0]);
  int st = 0;
  while (waitpid(p, &st, 0) < 0 && errno == EINTR) { /* retry */ }
  if (WIFEXITED(st)) return WEXITSTATUS(st);
  return -1;
}

/* Trim trailing whitespace/newlines in place. */
static void rstrip(char *s) {
  size_t n = strlen(s);
  while (n > 0 && (s[n-1] == '\n' || s[n-1] == '\r' || s[n-1] == ' ' ||
                   s[n-1] == '\t')) {
    s[--n] = '\0';
  }
}

/* Refuse to enable networking unless the host has the controlled-NAT
 * preconditions: pf enabled AND a nat rule covering the jail subnet. Both are
 * admin-provisioned (see docs/多平台差异清单.md); this runner never edits pf. */
static void require_controlled_nat(void) {
  char out[8192];

  char *info[] = {"/sbin/pfctl", "-s", "info", NULL};
  if (capture_argv(info, out, sizeof(out)) != 0 ||
      strstr(out, "Status: Enabled") == NULL) {
    runner_fail("controlled NAT not ready: pf is disabled/unreadable "
                "(host precondition). Use --no-network for an offline jail.");
  }

  char *nat[] = {"/sbin/pfctl", "-s", "nat", NULL};
  if (capture_argv(nat, out, sizeof(out)) != 0 ||
      strstr(out, g_net_subnet) == NULL) {
    runner_fail("controlled NAT not ready: no pf nat rule covers %s "
                "(host precondition; this runner never edits pf.conf). "
                "Use --no-network for an offline jail.", g_net_subnet);
  }
}

static void die(int rc, const char *fmt, ...) {
  va_list ap;
  va_start(ap, fmt);
  vfprintf(stderr, fmt, ap);
  va_end(ap);
  fputc('\n', stderr);
  exit(rc);
}

static void runner_fail(const char *fmt, ...) {
  va_list ap;
  /* Runner diagnostics are tagged so the harness can classify them as a
   * runner failure (command never ran) rather than a sandbox denial. */
  fprintf(stderr, "dsh-jail-run: ");
  va_start(ap, fmt);
  vfprintf(stderr, fmt, ap);
  va_end(ap);
  fputc('\n', stderr);
  /* Tear down any partial jail/mounts so a failed run never leaks. */
  cleanup();
  exit(DENY_RC);
}

/* Best-effort resource limits via rctl (controlled strings only — the jail
 * name is generated by us, never user input). Non-fatal: if racct is disabled
 * or a limit cannot be applied we only warn. */
static void apply_rctl(const char *name) {
  char cmd[256];
  snprintf(cmd, sizeof(cmd), "rctl -a 'jail:%s:maxproc:deny=256' 2>/dev/null", name);
  system(cmd);
  snprintf(cmd, sizeof(cmd), "rctl -a 'jail:%s:pcpu:deny=90' 2>/dev/null", name);
  system(cmd);
}

static void release_rctl(const char *name) {
  char cmd[256];
  snprintf(cmd, sizeof(cmd), "rctl -r 'jail:%s:maxproc' 2>/dev/null", name);
  system(cmd);
  snprintf(cmd, sizeof(cmd), "rctl -r 'jail:%s:pcpu' 2>/dev/null", name);
  system(cmd);
}

static void join(char *out, size_t n, const char *suffix) {
  snprintf(out, n, "%s%s", g_root, suffix);
}

/* Mount via /sbin/mount using execl (no shell — the arguments are validated
 * paths we control, so there is no command-injection surface). We fork so the
 * privileged parent keeps its root context for later mounts/jail creation. */
static void run_mount(const char *type, const char *src, const char *dst, int ro) {
  pid_t p = fork();
  if (p == 0) {
    if (src == NULL) /* source-less fs (tmpfs): pass the type as the source node */
      execl("/sbin/mount", "mount", "-t", type, "-o", ro ? "ro" : "rw", type, dst, (char *)NULL);
    else if (ro) execl("/sbin/mount", "mount", "-t", type, "-o", "ro", src, dst, (char *)NULL);
    else execl("/sbin/mount", "mount", "-t", type, "-o", "rw", src, dst, (char *)NULL);
    _exit(127);
  }
  int st;
  while (waitpid(p, &st, 0) < 0 && errno == EINTR) { /* retry */ }
  if (!(WIFEXITED(st) && WEXITSTATUS(st) == 0)) {
    runner_fail("mount %s (%s) at %s failed", type, src == NULL ? "" : src, dst);
  }
}

static void run_unmount(const char *dst) {
  pid_t p = fork();
  if (p == 0) { execl("/sbin/umount", "umount", dst, (char *)NULL); _exit(127); }
  int st;
  while (waitpid(p, &st, 0) < 0 && errno == EINTR) { /* retry */ }
  /* Best-effort; ignore failures (another pass or manual cleanup may clear). */
}

static void do_mount(const char *type, const char *src, const char *dst, int ro) {
  mkdirp(dst);  /* create intermediate dirs (e.g. <root>/usr/bin) */
  run_mount(type, src, dst, ro);
}

/* Mount a restricted devfs (ruleset 4 = jail-appropriate devices only) at the
 * jail's /dev. Done by hand (see comment at the jailparam_set call site). */
static void do_mount_devfs(const char *dst) {
  mkdirp(dst);
  pid_t p = fork();
  if (p == 0) {
    execl("/sbin/mount", "mount", "-t", "devfs", "-o", "ruleset=4", "devfs", dst, (char *)NULL);
    _exit(127);
  }
  int st;
  while (waitpid(p, &st, 0) < 0 && errno == EINTR) { /* retry */ }
  if (!(WIFEXITED(st) && WEXITSTATUS(st) == 0)) {
    runner_fail("mount devfs at %s failed", dst);
  }
}

/* Recursive mkdir (creates intermediate components). Paths are generated by us
 * (jail-root + a known suffix), so we tolerate EEXIST and only surface real
 * failures. */
static void mkdirp(const char *path) {
  char tmp[PATH_MAX];
  snprintf(tmp, sizeof(tmp), "%s", path);
  for (char *p = tmp + 1; *p != '\0'; p++) {
    if (*p == '/') {
      *p = '\0';
      mkdir(tmp, 0755);  /* ignore EEXIST */
      *p = '/';
    }
  }
  mkdir(tmp, 0755);
}

/* Forward signals to the child so the harness can terminate a session. */
static void on_signal(int sig) {
  if (g_child > 0) kill(g_child, sig);
}

static void cleanup(void) {
  if (g_jid > 0) {
    release_rctl(g_jailname);
    jail_remove(g_jid);   /* removes the jail (and any kernel-managed mounts) */
    g_jid = -1;
  }
  /* Destroy the host end of the vnet epair pair (its peer dies with it). Do
   * this after jail_remove so the peer is no longer owned by a live vnet. */
  if (g_epair_host[0] != '\0') {
    char *destroy[] = {"/sbin/ifconfig", g_epair_host, "destroy", NULL};
    (void)run_argv(destroy);
    g_epair_host[0] = '\0';
    g_epair_jail[0] = '\0';
  }
  if (g_root != NULL) {
    char p[PATH_MAX];
    for (int k = 0; SYS_RO_MOUNTS[k] != NULL; k++) {
      join(p, sizeof(p), SYS_RO_MOUNTS[k]);
      run_unmount(p);
    }
    join(p, sizeof(p), "/workspace"); run_unmount(p);
    join(p, sizeof(p), "/tmp"); run_unmount(p);
    join(p, sizeof(p), "/dev"); run_unmount(p);
    join(p, sizeof(p), "/var/run/ld-elf.so.hints"); run_unmount(p);
    /* The jail root tree only contains mounts + dirs we created; remove it
     * wholesale. We are still in the HOST context here (only the child is
     * jailed), so /bin/rm on the host is always available. */
    pid_t rp = fork();
    if (rp == 0) { execl("/bin/rm", "rm", "-rf", g_root, (char *)NULL); _exit(127); }
    int st; while (waitpid(rp, &st, 0) < 0 && errno == EINTR) { /* retry */ }
  }
}

int main(int argc, char **argv) {
  /* Capture the REAL caller identity BEFORE any setuid confusion. With the
   * setuid bit, getuid() is the invoking user (e.g. workbuddy) and geteuid()
   * is 0 (root). We keep the caller's uid/gid to drop into after attach. */
  uid_t ruid = getuid();
  gid_t rgid = getgid();

  const char *workspace = NULL;
  const char *mode = NULL;
  /* T-0637: network is ON by default (controlled NAT). Explicit CLI flags win
   * over DSH_JAIL_NETWORK; old --network keeps its meaning. */
  int want_network = 1;
  int net_explicit = 0;

  int i = 1;
  for (; i < argc; i++) {
    if (strcmp(argv[i], "--") == 0) { i++; break; }
    if (strcmp(argv[i], "--workspace") == 0 && i + 1 < argc) workspace = argv[++i];
    else if (strcmp(argv[i], "--mode") == 0 && i + 1 < argc) mode = argv[++i];
    else if (strcmp(argv[i], "--session") == 0 && i + 1 < argc) (void)argv[++i]; /* reserved */
    else if (strcmp(argv[i], "--network") == 0) { want_network = 1; net_explicit = 1; }
    else if (strcmp(argv[i], "--no-network") == 0) { want_network = 0; net_explicit = 1; }
    else runner_fail("unknown/incomplete argument: %s", argv[i]);
  }
  if (workspace == NULL || mode == NULL) {
    die(USAGE_RC, "usage: %s --workspace <root> --mode <read-only|workspace-write> "
                  "[--session <id>] [--network|--no-network] -- <command...>", JAIL_BIN);
  }
  if (strcmp(mode, "read-only") != 0 && strcmp(mode, "workspace-write") != 0) {
    runner_fail("invalid --mode %s (want read-only|workspace-write)", mode);
  }
  if (i >= argc) runner_fail("no command supplied after --");
  char **command = &argv[i];

  if (!net_explicit) {
    const char *envnet = getenv("DSH_JAIL_NETWORK");
    if (envnet != NULL && *envnet != '\0') {
      if (strcmp(envnet, "0") == 0 || strcmp(envnet, "false") == 0 ||
          strcmp(envnet, "no") == 0 || strcmp(envnet, "off") == 0) {
        want_network = 0;
      } else {
        want_network = 1;
      }
    }
  }

  if (want_network) {
    /* Environment overrides for non-default NAT topologies; strictly
     * validated because these values reach root-owned execv() calls. */
    const char *v;
    if ((v = getenv("DSH_JAIL_NET_SUBNET")) != NULL && *v != '\0') {
      if (!safe_token(v, "./:")) runner_fail("unsafe DSH_JAIL_NET_SUBNET: %s", v);
      g_net_subnet = v;
    }
    if ((v = getenv("DSH_JAIL_NET_GATEWAY")) != NULL && *v != '\0') {
      if (!safe_token(v, "./:")) runner_fail("unsafe DSH_JAIL_NET_GATEWAY: %s", v);
      g_net_gateway = v;
    }
    if ((v = getenv("DSH_JAIL_NET_BRIDGE")) != NULL && *v != '\0') {
      if (!safe_token(v, "")) runner_fail("unsafe DSH_JAIL_NET_BRIDGE: %s", v);
      g_net_bridge = v;
    }
  }

  /* Validate the workspace: absolute, realpath-resolved, no traversal. */
  if (workspace[0] != '/') runner_fail("workspace must be absolute: %s", workspace);
  char resolved[PATH_MAX];
  if (realpath(workspace, resolved) == NULL) {
    runner_fail("realpath %s: %s", workspace, strerror(errno));
  }
  if (strcmp(resolved, "/") == 0) runner_fail("refusing to jail the host root");

  /* T-0637: fail closed if the controlled-NAT preconditions are missing —
   * never fall back to a shared-stack (ip4=inherit) or unrestricted jail. */
  if (want_network) require_controlled_nat();

  /* Choose a root-owned, mode-0700 base for the jail root. */
  const char *bases[] = {"/var/run/dsh-jails", "/tmp/dsh-jails", NULL};
  const char *base = NULL;
  for (int b = 0; bases[b] != NULL; b++) {
    if (mkdir(bases[b], 0700) == 0 || errno == EEXIST) { base = bases[b]; break; }
  }
  if (base == NULL) runner_fail("cannot create a jail base directory");

  char template[PATH_MAX];
  snprintf(template, sizeof(template), "%s/dsh-jail.XXXXXX", base);
  g_root = mkdtemp(template);
  if (g_root == NULL) runner_fail("mkdtemp: %s", strerror(errno));
  /* The jail root must be traversable by the (dropped) sandbox user, otherwise
   * chdir("/workspace") fails with EACCES once we are no longer root. We give
   * "other" execute-only (--x) so the sandboxed uid can walk through to its
   * mounts but cannot list the root directory's contents. */
  chmod(g_root, 0711);

  /* Jail name (alphanumeric only — used in rctl/system strings). */
  char jn[64];
  unsigned long r = (unsigned long)getpid() ^ (unsigned long)time(NULL);
  snprintf(jn, sizeof(jn), "dsh%lu", r & 0xffffffffUL);
  g_jailname = jn;

  /* Create the in-jail directory layout. */
  for (int k = 0; SYS_RO_MOUNTS[k] != NULL; k++) {
    char d[PATH_MAX];
    join(d, sizeof(d), SYS_RO_MOUNTS[k]);
    mkdirp(d);
  }
  char devp[PATH_MAX]; join(devp, sizeof(devp), "/dev"); mkdirp(devp);
  char wsp[PATH_MAX]; join(wsp, sizeof(wsp), "/workspace"); mkdirp(wsp);
  char tmp[PATH_MAX]; join(tmp, sizeof(tmp), "/tmp"); mkdirp(tmp);

  /* The dynamic linker relies on the ldconfig hints (/var/run/ld-elf.so.hints)
   * to know where to search for shared libraries — notably /usr/local/lib,
   * where the ports `bash` and many tools keep their libs. The jail has no
   * such file by default, so we nullfs-mount the host's (read-only) hints in.
   * Target is g_root/var/run/ld-elf.so.hints, which sits under a plain /var
   * dir (not under any nullfs mount), so no nesting/deadlock. */
  char hintdir[PATH_MAX]; join(hintdir, sizeof(hintdir), "/var/run");
  mkdirp(hintdir);
  char hintfile[PATH_MAX]; join(hintfile, sizeof(hintfile), "/var/run/ld-elf.so.hints");
  int hf = open(hintfile, O_CREAT | O_RDONLY, 0444);
  if (hf >= 0) close(hf);
  do_mount("nullfs", "/var/run/ld-elf.so.hints", hintfile, 1);

  /* Read-only system view. */
  for (int k = 0; SYS_RO_MOUNTS[k] != NULL; k++) {
    char dst[PATH_MAX];
    join(dst, sizeof(dst), SYS_RO_MOUNTS[k]);
    do_mount("nullfs", SYS_RO_MOUNTS[k], dst, 1);
  }
  /* Workspace: rw for workspace-write, ro for read-only. */
  do_mount("nullfs", resolved, wsp, strcmp(mode, "read-only") == 0 ? 1 : 0);
  /* Fresh tmpfs for /tmp. */
  do_mount("tmpfs", NULL, tmp, 0);
  /* The tmpfs mountpoint is created 0755 root-owned; make it world-writable and
   * sticky (like a real /tmp) so the (privilege-dropped) sandbox user can
   * actually use it. Done while still root, before the child drops privileges. */
  if (chmod(tmp, 01777) != 0) runner_fail("chmod /tmp: %s", strerror(errno));
  /* devfs (restricted ruleset) — mounted manually because the jailparam
   * "mount.devfs" import fails with ENOENT on this box and a failed import
   * leaves jp_value NULL, which makes jailparam_set segfault. */
  do_mount_devfs(devp);

  /* ---- T-0637 controlled-NAT plumbing: vnet + epair on the host bridge ---- */
  if (want_network) {
    char out[256];
    char *mk[] = {"/sbin/ifconfig", "epair", "create", NULL};
    if (capture_argv(mk, out, sizeof(out)) != 0)
      runner_fail("ifconfig epair create failed");
    rstrip(out);
    if (strncmp(out, "epair", 5) != 0 || !safe_token(out, ""))
      runner_fail("unexpected epair name: %s", out);
    snprintf(g_epair_host, sizeof(g_epair_host), "%s", out);
    size_t ln = strlen(out);
    if (ln < 6 || out[ln-1] != 'a')
      runner_fail("unexpected epair name (want *a): %s", out);
    snprintf(g_epair_jail, sizeof(g_epair_jail), "%.*sb", (int)(ln - 1), out);

    char *up[] = {"/sbin/ifconfig", g_epair_host, "up", NULL};
    if (run_argv(up) != 0)
      runner_fail("ifconfig %s up failed", g_epair_host);
    char *addm[] = {"/sbin/ifconfig", (char *)g_net_bridge, "addm",
                    g_epair_host, NULL};
    if (run_argv(addm) != 0)
      runner_fail("ifconfig %s addm %s failed", g_net_bridge, g_epair_host);

    /* Build <prefix>.<200+pid%40>/<mask> from the configured subnet. */
    char net[64], mask[16];
    snprintf(net, sizeof(net), "%s", g_net_subnet);
    char *slashp = strchr(net, '/');
    if (slashp == NULL) runner_fail("bad NAT subnet (want a.b.c.0/24): %s", g_net_subnet);
    snprintf(mask, sizeof(mask), "%s", slashp + 1);
    *slashp = '\0';
    char *lastdot = strrchr(net, '.');
    if (lastdot == NULL) runner_fail("bad NAT subnet: %s", g_net_subnet);
    *lastdot = '\0';
    unsigned octet = 200u + ((unsigned)getpid() % 40u);
    snprintf(g_jail_ip, sizeof(g_jail_ip), "%s.%u/%s", net, octet, mask);
  }

  /* Create the jail (persist=1 so we can remove it deterministically).
   * We deliberately do NOT pass mount.devfs/devfs_ruleset jailparams for the
   * reason above; devfs is mounted by hand instead.
   *
   * Networked jails get a fresh vnet (never ip4=inherit): the epair peer is
   * moved into that vnet after creation, and pf NAT gives the jail a distinct
   * source address for allowlisting/audit. Offline jails keep ip4/ip6=disable. */
  struct jailparam jp[8];
  int jpn = 0;
  memset(jp, 0, sizeof(jp));
  jailparam_init(&jp[jpn], "name"); jailparam_import(&jp[jpn], jn); jpn++;
  jailparam_init(&jp[jpn], "path"); jailparam_import(&jp[jpn], g_root); jpn++;
  jailparam_init(&jp[jpn], "host.hostname"); jailparam_import(&jp[jpn], "dsh-jail"); jpn++;
  jailparam_init(&jp[jpn], "enforce_statfs"); jailparam_import(&jp[jpn], "2"); jpn++;
  jailparam_init(&jp[jpn], "persist"); jailparam_import(&jp[jpn], "1"); jpn++;
  if (want_network) {
    jailparam_init(&jp[jpn], "vnet"); jailparam_import(&jp[jpn], "new"); jpn++;
  } else {
    jailparam_init(&jp[jpn], "ip4"); jailparam_import(&jp[jpn], "disable"); jpn++;
    jailparam_init(&jp[jpn], "ip6"); jailparam_import(&jp[jpn], "disable"); jpn++;
  }

  g_jid = jailparam_set(jp, jpn, JAIL_CREATE);
  for (int k = 0; k < jpn; k++) jailparam_free(&jp[k], 1);
  if (g_jid < 0) runner_fail("jailparam_set: %s", strerror(errno));

  if (want_network) {
    char jid[32];
    snprintf(jid, sizeof(jid), "%d", g_jid);
    char *vnet[] = {"/sbin/ifconfig", g_epair_jail, "vnet", jid, NULL};
    if (run_argv(vnet) != 0)
      runner_fail("moving %s into vnet %s failed", g_epair_jail, jid);
    /* Audit line: identifies the exact egress identity for this jail. It does
     * NOT match the harness runner-failure signature, so a normal command that
     * exits 125 is still classified by the command itself. */
    const char *allow = getenv("DSH_JAIL_NET_ALLOW");
    fprintf(stderr, "dsh-jail-net: mode=controlled-nat jail=%s ip=%s subnet=%s "
                    "gateway=%s bridge=%s allow=%s\n",
            jn, g_jail_ip, g_net_subnet, g_net_gateway, g_net_bridge,
            (allow != NULL && *allow != '\0') ? allow : "host-pf-default");
  }

  apply_rctl(jn);

  /* Forward termination signals to the child. */
  signal(SIGTERM, on_signal);
  signal(SIGINT, on_signal);
  signal(SIGABRT, on_signal);

  pid_t pid = fork();
  if (pid < 0) runner_fail("fork: %s", strerror(errno));

  if (pid == 0) {
    /* Child: enter the jail, drop privileges, run the command. */
    if (jail_attach(g_jid) != 0) {
      fprintf(stderr, "dsh-jail-run: jail_attach: %s\n", strerror(errno));
      _exit(DENY_RC);
    }
    /* T-0637: configure the vnet interface while still root, before dropping
     * to the caller. Failures here are runner failures (command never runs). */
    if (want_network) {
      /* ifconfig/route are chatty ("eth0", "add net default: ..."). Their
       * output must not pollute the confined command's stdout, so mute stdout
       * for the setup window and restore it before exec. */
      int saved_out = dup(STDOUT_FILENO);
      int nul = open("/dev/null", O_WRONLY);
      if (nul >= 0) (void)dup2(nul, STDOUT_FILENO);
      char *rn[] = {"/sbin/ifconfig", g_epair_jail, "name", "eth0", NULL};
      int rc = run_argv(rn);
      if (rc == 0) {
        char *addr[] = {"/sbin/ifconfig", "eth0", "inet", g_jail_ip, "up", NULL};
        rc = run_argv(addr);
      }
      if (rc == 0) {
        char *rt[] = {"/sbin/route", "add", "default", (char *)g_net_gateway, NULL};
        rc = run_argv(rt);
      }
      if (nul >= 0) close(nul);
      if (saved_out >= 0) {
        (void)dup2(saved_out, STDOUT_FILENO);
        close(saved_out);
      }
      if (rc != 0) {
        fprintf(stderr, "dsh-jail-run: configuring vnet eth0 %s via %s failed\n",
                g_jail_ip, g_net_gateway);
        _exit(DENY_RC);
      }
    }
    /* Drop to the original caller (never root). */
    if (setgroups(1, &rgid) != 0 ||
        setgid(rgid) != 0 ||
        setuid(ruid) != 0) {
      fprintf(stderr, "dsh-jail-run: privilege drop failed: %s\n", strerror(errno));
      _exit(DENY_RC);
    }
    /* Land in the workspace view; give the sandboxed process a sane HOME. */
    if (chdir(IN_JAIL_WORKSPACE) != 0) {
      fprintf(stderr, "dsh-jail-run: chdir %s: %s\n", IN_JAIL_WORKSPACE, strerror(errno));
      _exit(DENY_RC);
    }
    setenv("HOME", IN_JAIL_WORKSPACE, 1);
    execvp(command[0], command);
    fprintf(stderr, "dsh-jail-run: exec %s: %s\n", command[0], strerror(errno));
    _exit(127);
  }

  /* Parent: wait for the command, then clean up. */
  g_child = pid;
  int status = 0;
  while (waitpid(pid, &status, 0) < 0 && errno == EINTR) { /* retry */ }
  g_child = 0;

  cleanup();

  if (WIFEXITED(status)) exit(WEXITSTATUS(status));
  if (WIFSIGNALED(status)) exit(128 + WTERMSIG(status));
  exit(DENY_RC);
}
