"""Tell Bing (and the other IndexNow search engines) which pages are new or changed.

Free, no account: the key file at the site root proves we own the pages. Compares the sitemap
with the one in the previous commit. Until one full submission has been accepted (the file
indexnow.ok, committed by the workflow), every run submits every page; --all forces that.
The first tries can get 403 while IndexNow checks the key file; the next day's run tries again."""
import json, os, re, subprocess, sys, urllib.request

KEY = "693eb64719cfb69e287552440ba1c67f"
HOST = "raresoulscom-wq.github.io"
SITE = f"https://{HOST}/smartshed"


def urls(xml: str) -> dict:
    return dict(re.findall(r"<loc>([^<]+)</loc>(?:<lastmod>([^<]+)</lastmod>)?", xml))


def main():
    now = urls(open("sitemap.xml").read())
    if "--all" in sys.argv or not os.path.exists("indexnow.ok"):
        todo = list(now)
    else:
        try:
            before = urls(subprocess.run(["git", "show", "HEAD~1:sitemap.xml"], capture_output=True, text=True,
                                         check=True).stdout)
        except subprocess.CalledProcessError:
            before = {}
        todo = [u for u, m in now.items() if before.get(u, "?") != m]
    if not todo:
        print("indexnow: nothing new")
        return
    ok = True
    for i in range(0, len(todo), 10000):
        body = json.dumps({"host": HOST, "key": KEY, "keyLocation": f"{SITE}/{KEY}.txt",
                           "urlList": todo[i:i + 10000]}).encode()
        req = urllib.request.Request("https://api.indexnow.org/indexnow", data=body, method="POST",
                                     headers={"Content-Type": "application/json; charset=utf-8"})
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                print(f"indexnow: {len(todo[i:i + 10000])} pages sent, HTTP {r.status}")
        except (urllib.error.HTTPError, urllib.error.URLError) as e:
            ok = False
            print(f"indexnow: {e} {getattr(e, 'read', lambda: b'')()[:200]!r}")   # never fails the page build
    if ok and not os.path.exists("indexnow.ok"):
        open("indexnow.ok", "w").write("every page has been submitted once\n")


if __name__ == "__main__":
    main()
