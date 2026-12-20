# -*- coding: utf-8 -*-
"""T-1135：原生编译结果跨用例/跨 xdist worker 复用缓存。

目的：多条源码原生编译门禁反复编译同一入口（如 `src/总入口.light`、
`src/web服务器.light`）耗时远超单测 60s 超时且拖长 CI；此处在**不改变被测编译
产物**的前提下，按「源码树内容指纹 + 搜索路径顺序 + 平台 + 编译器环境 + 优化级」
复用同一次真实编译的结果（成功产物或失败异常）。

- 缓存目录默认在系统临时目录下（可用 `LH_NATIVE_COMPILE_CACHE_DIR` 覆盖）；
- `LH_NATIVE_COMPILE_CACHE_DISABLE=1` 可关闭缓存，直接走原编译入口；
- 锁使用原子 mkdir，兼容 Windows / Linux / macOS / FreeBSD；过期锁自动清理；
- 产物以 `shutil.copy2` 复制到调用方指定输出路径，返回该路径，语义与直接编译一致；
- 失败结果缓存并重建同类异常（尽量保持类型名与文案，断言强度不变）。
"""
from __future__ import annotations

import hashlib
import importlib
import json
import os
import shutil
import sys
import tempfile
import time

_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
_NATIVE_STUBS = os.path.join(_ROOT, "native_stubs")

_TREE_SIG_CACHE = {}
_TREE_DIGEST_CACHE = {}
_LOCK_STALE_SEC = 600.0
_LOCK_WAIT_SEC = 480.0


def _dir_signature(directory):
    entries = []
    try:
        for name in sorted(os.listdir(directory)):
            if not (name.endswith(".light") or name.endswith(".py")):
                continue
            fp = os.path.join(directory, name)
            try:
                st = os.stat(fp)
            except OSError:
                continue
            if os.path.isfile(fp):
                entries.append((name, st.st_size, st.st_mtime_ns))
    except OSError:
        pass
    return tuple(entries)


def _dir_digest(directory):
    ap = os.path.abspath(directory)
    sig = _dir_signature(ap)
    cached = _TREE_SIG_CACHE.get(ap)
    if cached == sig and ap in _TREE_DIGEST_CACHE:
        return _TREE_DIGEST_CACHE[ap]
    h = hashlib.sha256()
    h.update(ap.encode("utf-8", "surrogatepass"))
    h.update(b"\0")
    for name, size, _mtime in sig:
        fp = os.path.join(ap, name)
        h.update(name.encode("utf-8", "surrogatepass"))
        h.update(b"\0")
        h.update(str(size).encode("ascii"))
        h.update(b"\0")
        try:
            with open(fp, "rb") as fh:
                while True:
                    chunk = fh.read(1 << 20)
                    if not chunk:
                        break
                    h.update(chunk)
        except OSError:
            pass
    digest = h.hexdigest()
    _TREE_SIG_CACHE[ap] = sig
    _TREE_DIGEST_CACHE[ap] = digest
    return digest


def _cache_key(source_path, search_paths, optimize_level):
    h = hashlib.sha256()
    h.update(os.name.encode("ascii"))
    h.update(b"\0")
    h.update(sys.platform.encode("ascii"))
    h.update(b"\0")
    h.update(sys.version.encode("utf-8"))
    h.update(b"\0")
    for name in ("LIGHT_CLANG", "INCLUDE"):
        h.update((os.environ.get(name) or "").encode("utf-8"))
        h.update(b"\0")
    h.update(str(optimize_level).encode("ascii"))
    h.update(b"\0")
    for p in search_paths:
        h.update(_dir_digest(p).encode("ascii"))
        h.update(b"\0")
    ap = os.path.abspath(source_path)
    h.update(ap.encode("utf-8", "surrogatepass"))
    h.update(b"\0")
    try:
        with open(ap, "rb") as fh:
            h.update(fh.read())
    except OSError:
        pass
    return h.hexdigest()


def _default_compile(source_path, output_path, search_paths, optimize_level):
    if _NATIVE_STUBS not in sys.path:
        sys.path.insert(0, _NATIVE_STUBS)
    if _ROOT not in sys.path:
        sys.path.insert(0, _ROOT)
    import dual_track as dt  # noqa: PLC0415
    return dt.compile_native_light(
        source_path, output_path, search_paths=search_paths,
        optimize_level=optimize_level,
    )


def _reconstruct_exc(info):
    mod_name = info.get("module") or ""
    qualname = info.get("qualname") or info.get("name") or ""
    msg = info.get("msg") or ""
    candidates = []
    if mod_name:
        candidates.append(mod_name)
    lm = os.environ.get("LIGHT_MERGE")
    inserted = []
    if lm and lm not in sys.path:
        sys.path.insert(0, lm)
        inserted.append(lm)
    try:
        for name in candidates:
            try:
                mod = importlib.import_module(name)
            except Exception:  # noqa: BLE001
                continue
            obj = mod
            ok = True
            for part in qualname.split("."):
                if hasattr(obj, part):
                    obj = getattr(obj, part)
                else:
                    ok = False
                    break
            if ok and isinstance(obj, type) and issubclass(obj, BaseException):
                try:
                    return obj(msg)
                except Exception:  # noqa: BLE001
                    pass
    finally:
        for p in inserted:
            try:
                sys.path.remove(p)
            except ValueError:
                pass
    return RuntimeError(msg)


def _read_meta(meta_path):
    try:
        with open(meta_path, encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:  # noqa: BLE001
        return None


def _write_meta(meta_path, payload):
    tmp = "%s.%d.%d.tmp" % (meta_path, os.getpid(), time.time_ns())
    with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(payload, fh, ensure_ascii=False)
    os.replace(tmp, meta_path)


def _acquire_lock(lock_dir):
    deadline = time.monotonic() + _LOCK_WAIT_SEC
    while True:
        try:
            os.mkdir(lock_dir)
            return True
        except FileExistsError:
            try:
                age = time.time() - os.path.getmtime(lock_dir)
                if age > _LOCK_STALE_SEC:
                    try:
                        os.rmdir(lock_dir)
                    except OSError:
                        pass
                    continue
            except OSError:
                continue
            if time.monotonic() >= deadline:
                return False
            time.sleep(0.25)
        except FileNotFoundError:
            continue
        except OSError:
            # 缓存目录不可写/网络文件系统异常：退化为不缓存直接编译
            return False


def _copy_artifact(src, dst):
    os.makedirs(os.path.dirname(os.path.abspath(dst)), exist_ok=True)
    tmp = "%s.%d.%d.tmp" % (dst, os.getpid(), time.time_ns())
    shutil.copy2(src, tmp)
    os.replace(tmp, dst)


def compile_cached(source_path, output_path, search_paths, optimize_level=0,
                   compile_fn=None):
    """带跨进程缓存的 compile_native_light 等价入口（返回产出的 output_path）。"""
    compile_fn = compile_fn or _default_compile
    if os.environ.get("LH_NATIVE_COMPILE_CACHE_DISABLE") == "1":
        return compile_fn(source_path, output_path, search_paths, optimize_level)

    try:
        key = _cache_key(source_path, search_paths, optimize_level)
    except Exception:  # noqa: BLE001
        return compile_fn(source_path, output_path, search_paths, optimize_level)
    cache_root = os.environ.get("LH_NATIVE_COMPILE_CACHE_DIR") or os.path.join(
        tempfile.gettempdir(), "lh-native-compile-cache-v1")
    entry_dir = os.path.join(cache_root, key)
    meta_path = os.path.join(entry_dir, "meta.json")
    suffix = ".exe" if os.name == "nt" else ""
    artifact = os.path.join(entry_dir, "artifact" + suffix)
    lock_dir = entry_dir + ".lock"

    try:
        os.makedirs(entry_dir, exist_ok=True)
    except OSError:
        return compile_fn(source_path, output_path, search_paths, optimize_level)

    def _serve_from_cache():
        meta = _read_meta(meta_path)
        if not meta:
            return None
        if meta.get("ok"):
            if os.path.isfile(artifact) and os.path.getsize(artifact) > 0:
                _copy_artifact(artifact, output_path)
                return output_path
            return None
        info = meta.get("exc") or {}
        raise _reconstruct_exc(info)

    hit = _serve_from_cache()
    if hit is not None:
        return hit

    locked = _acquire_lock(lock_dir)
    if not locked:
        return compile_fn(source_path, output_path, search_paths, optimize_level)
    try:
        # 等锁期间可能已有其他 worker 写完缓存
        hit = _serve_from_cache()
        if hit is not None:
            return hit
        tmp_art = os.path.join(
            entry_dir, "artifact.%d.%d.tmp%s" % (os.getpid(), time.time_ns(), suffix))
        try:
            produced = compile_fn(source_path, tmp_art, search_paths, optimize_level)
            src_file = produced if produced and os.path.isfile(produced) else tmp_art
            if not os.path.isfile(src_file):
                # 编译返回成功但产物缺失：不写成功缓存，直接报错保持原语义
                raise RuntimeError("原生编译未产出可执行文件：%s" % source_path)
            os.replace(src_file, artifact)
            _write_meta(meta_path, {
                "ok": True,
                "size": os.path.getsize(artifact),
                "source": os.path.abspath(source_path),
            })
            _copy_artifact(artifact, output_path)
            return output_path
        except Exception as exc:  # noqa: BLE001
            if os.path.isfile(tmp_art):
                try:
                    os.remove(tmp_art)
                except OSError:
                    pass
            _write_meta(meta_path, {
                "ok": False,
                "source": os.path.abspath(source_path),
                "exc": {
                    "module": type(exc).__module__,
                    "qualname": type(exc).__qualname__,
                    "name": type(exc).__name__,
                    "msg": str(exc),
                },
            })
            raise
    finally:
        if locked:
            try:
                os.rmdir(lock_dir)
            except OSError:
                pass
