#!/usr/bin/env python3
"""Rebuilds the libsqlite3.so files that ship with Dragon in app/native/android/jniLibs.

Apps and package users never need this. Run it only to move Dragon to a newer SQLite.
It downloads the source from sqlite.org, checks its hash and compiles it with the Android NDK.

    python tools/build_android_sqlite.py
    python tools/build_android_sqlite.py --ndk C:\\path\\to\\ndk\\27.0.12077973
"""
import argparse
import hashlib
import io
import os
import re
import subprocess
import sys
import urllib.request
import zipfile

SITE = "https://sqlite.org/"
ABIS = {"arm64-v8a": "aarch64-linux-android21",
        "armeabi-v7a": "armv7a-linux-androideabi21",
        "x86_64": "x86_64-linux-android21"}


def fetch(url):
    request = urllib.request.Request(url, headers={"User-Agent": "dragon-get-sqlite"})
    with urllib.request.urlopen(request, timeout=60) as reply:
        return reply.read()


def amalgamation():
    # the download page carries a list for scripts: PRODUCT,version,path,size,sha3
    page = fetch(SITE + "download.html").decode("utf-8", "replace")
    found = re.search(r"PRODUCT,([\d.]+),(\d{4}/sqlite-amalgamation-\d+\.zip),\d+,([0-9a-f]{64})", page)
    if not found:
        sys.exit("Could not find the source download on %sdownload.html" % SITE)
    version, path, digest = found.groups()
    print("Downloading SQLite %s" % version)
    data = fetch(SITE + path)
    if hashlib.sha3_256(data).hexdigest() != digest:
        sys.exit("The download does not match its published hash. Nothing was built.")
    return zipfile.ZipFile(io.BytesIO(data))


def version_key(name):
    return [int(part) if part.isdigit() else 0 for part in re.split(r"[.\-]", name)]


def find_ndk():
    for name in ("ANDROID_NDK_HOME", "ANDROID_NDK_ROOT"):
        if os.environ.get(name) and os.path.isdir(os.environ[name]):
            return os.environ[name]
    sdks = [os.environ.get("ANDROID_HOME"), os.environ.get("ANDROID_SDK_ROOT")]
    if os.environ.get("LOCALAPPDATA"):
        sdks.append(os.path.join(os.environ["LOCALAPPDATA"], "Android", "Sdk"))
    sdks.append(os.path.expanduser("~/Android/Sdk"))
    for sdk in sdks:
        folder = os.path.join(sdk, "ndk") if sdk else ""
        if os.path.isdir(folder) and os.listdir(folder):
            return os.path.join(folder, max(os.listdir(folder), key=version_key))
    return None


def find_clang(ndk):
    prebuilt = os.path.join(ndk, "toolchains", "llvm", "prebuilt")
    for host in sorted(os.listdir(prebuilt)) if os.path.isdir(prebuilt) else []:
        for name in ("clang.exe", "clang"):
            path = os.path.join(prebuilt, host, "bin", name)
            if os.path.isfile(path):
                return path
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--ndk", help="NDK folder, if it is not found by itself")
    options = parser.parse_args()
    ndk = options.ndk or find_ndk()
    clang = find_clang(ndk) if ndk else None
    if not clang:
        sys.exit("No Android NDK found. In Android Studio: Settings > Languages & Frameworks > Android SDK >"
                 " SDK Tools, tick 'NDK (Side by side)', Apply. Then run this again.")
    here = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "app")
    work = os.path.join(here, "native", "source")
    os.makedirs(work, exist_ok=True)
    archive = amalgamation()
    for entry in archive.namelist():
        name = entry.rsplit("/", 1)[-1]
        if name in ("sqlite3.c", "sqlite3.h"):
            with open(os.path.join(work, name), "wb") as out:
                out.write(archive.read(entry))
    for abi, target in ABIS.items():
        folder = os.path.join(here, "native", "android", "jniLibs", abi)
        os.makedirs(folder, exist_ok=True)
        print("Building %s" % abi)
        subprocess.run([clang, "--target=" + target, "-shared", "-fPIC", "-O2", "-s",
                        "-DSQLITE_THREADSAFE=1", "-DSQLITE_ENABLE_FTS5",
                        "-Wl,-soname,libsqlite3.so", "-Wl,-z,max-page-size=16384",
                        os.path.join(work, "sqlite3.c"), "-o", os.path.join(folder, "libsqlite3.so"),
                        "-lm", "-ldl"], check=True)
    print("Done. Build the app again.")


if __name__ == "__main__":
    main()
