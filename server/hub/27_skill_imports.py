# Part of stellai_hub.py: build_hub.py joins server/hub/*.py in order into one file (one shared namespace).
# ---- Skill imports: how-to guides from GitHub repositories (the agentskills.io SKILL.md format) ---------------------
# A repository holds folders with a SKILL.md each (a few lines of front matter: name, description; then the steps).
# Importing reads them at one exact commit (pinned), shows what they are in the approval inbox, and only after an OK
# saves them as Stella's skills. Only the text is used: scripts or programs that come with a skill are never run.
# "Check for updates" looks for a newer commit and asks again before replacing anything.
SKILL_IMPORT_MAX = 40


def _parse_skill_md(text):
    """(meta, body) from a SKILL.md."""
    meta, body = {}, text
    m = re.match(r"^---\s*\n([\s\S]*?)\n---\s*\n?", text)
    if m:
        body = text[m.end():]
        key = None
        for line in m.group(1).splitlines():
            if re.match(r"^\s", line) and key:          # a folded value continues ("description: >")
                meta[key] = (meta[key] + " " + line.strip()).strip()
                continue
            k, _, v = line.partition(":")
            if k.strip() and not k.startswith(" "):
                key = k.strip().lower()
                meta[key] = v.strip().strip("\"'").lstrip(">|").strip()
    return meta, body.strip()


def _skill_slug(name):
    s = re.sub(r"[^a-z0-9-]+", "-", str(name).lower()).strip("-")[:40]
    return s if SKILL_NAME.fullmatch(s or "") else ""


def skill_import_scan(repo, ref=""):
    """Finds the skills in a repository at one commit. Returns {repo, sha, skills: [{name, description, path, size}]}."""
    repo = _repo({"repo": repo})
    ref = str(ref or "").strip() or _gh("GET", f"/repos/{repo}").get("default_branch", "main")
    sha = ref if re.fullmatch(r"[0-9a-f]{40}", ref) else \
        _gh("GET", f"/repos/{repo}/commits/{urllib.parse.quote(ref, safe='')}").get("sha", "")
    if not re.fullmatch(r"[0-9a-f]{40}", sha):
        raise RuntimeError("couldn't find that branch or commit")
    tree = _gh("GET", f"/repos/{repo}/git/trees/{sha}?recursive=1").get("tree") or []
    paths = [t["path"] for t in tree if t.get("type") == "blob" and t["path"].split("/")[-1] == "SKILL.md"]
    found = []
    for p in paths[:SKILL_IMPORT_MAX]:
        raw = _gh("GET", f"/repos/{repo}/contents/{_q(p)}?ref={sha}", accept="application/vnd.github.raw", raw=True)
        meta, body = _parse_skill_md(raw.decode("utf-8", "replace"))
        folder = p.rsplit("/", 1)[0] if "/" in p else repo.split("/")[1]
        name = _skill_slug(meta.get("name") or folder.split("/")[-1])
        if not name or not body:
            continue
        found.append({"name": name, "description": " ".join(meta.get("description", "").split())[:160] or name,
                      "path": p, "size": len(body), "body": body,
                      "extra_files": sum(1 for t in tree if t.get("type") == "blob" and
                                         t["path"].startswith(folder + "/") and t["path"] != p)})
    if not found:
        raise RuntimeError("no SKILL.md files found in that repository")
    return {"repo": repo, "sha": sha, "ref": ref, "skills": found}


def skill_import_request(repo, ref="", names=None):
    if not feature_on("skill_imports"):
        raise ValueError("skill imports are switched off (Settings → Features)")
    scan = skill_import_scan(repo, ref)
    chosen = [s for s in scan["skills"] if not names or s["name"] in names]
    if not chosen:
        raise ValueError("none of those skills are in the repository")
    clash = [s["name"] for s in chosen if skill_get(s["name"])]
    detail = "\n".join(f"- {s['name']}: {s['description']}" + (f" ({s['extra_files']} extra files not used)"
                                                                 if s["extra_files"] else "") for s in chosen)
    detail += f"\nFrom {scan['repo']} at commit {scan['sha'][:10]}. Only the text is used; nothing is run."
    if clash:
        detail += "\nReplaces your skills: " + ", ".join(clash)
    approval_request("install", f"Import {len(chosen)} skill(s) from {scan['repo']}", detail, tool="skill_import",
                     args={"repo": scan["repo"], "sha": scan["sha"], "names": [s["name"] for s in chosen]},
                     risk="normal", wait=7 * 86400)
    return {"waiting_for_approval": True, "repo": scan["repo"], "sha": scan["sha"],
            "skills": [{k: s[k] for k in ("name", "description", "size", "extra_files")} for s in chosen]}


def _skill_import_decided(args, ok):
    if not ok:
        return
    scan = skill_import_scan(args["repo"], args["sha"])     # read again at exactly the approved commit
    if scan["sha"] != args["sha"]:
        raise RuntimeError("the repository changed while waiting; import it again")
    names = set(args.get("names") or [])
    saved = []
    for s in scan["skills"]:
        if names and s["name"] not in names:
            continue
        body = s["body"]
        if len(body) > SKILL_MAX:
            body = body[:SKILL_MAX - 80].rsplit("\n", 1)[0] + "\n\n(Shortened on import; the full guide is on GitHub.)"
        skill_save({"name": s["name"], "description": s["description"], "body": body},
                   source=f"import:{scan['repo']}@{scan['sha'][:12]}")
        saved.append(s["name"])
    imports = _read_json("skill-imports.json", {})
    imports[scan["repo"]] = {"sha": scan["sha"], "names": saved, "at": _now_ms()}
    _write_json("skill-imports.json", imports)
    for n in saved:
        timeline_add("install", f"Imported the skill {n}", f"{scan['repo']}@{scan['sha'][:10]}",
                     undo={"kind": "skill", "name": n})
    alert_add(f"Imported {len(saved)} skill(s)", ", ".join(saved), kind="task")


APPROVAL_HANDLERS["skill_import"] = _skill_import_decided


def skill_imports_status():
    out = []
    for repo, v in _read_json("skill-imports.json", {}).items():
        out.append({"repo": repo, "sha": v.get("sha", ""), "skills": v.get("names", []), "at": v.get("at", 0)})
    return {"imports": out, "enabled": feature_on("skill_imports")}


def skill_import_check_update(repo):
    cur = _read_json("skill-imports.json", {}).get(repo)
    if not cur:
        raise ValueError("that repository hasn't been imported")
    scan = skill_import_scan(repo)
    if scan["sha"] == cur["sha"]:
        return {"up_to_date": True}
    return skill_import_request(repo, scan["sha"], cur.get("names") or None)


def tool_import_skills(args):
    r = skill_import_request(args.get("repo"), args.get("ref") or "", args.get("names") or None)
    return {**r, "note": "Nothing is saved until the user approves it in the inbox."}, \
        f"Asked to import {len(r['skills'])} skill(s) from {r['repo']} (needs your OK)"


SERVER_TOOLS["import_skills"] = (tool_import_skills, _fn(
    "import_skills", "Import skills (SKILL.md how-to guides) from a GitHub repository. Only when the user asks; it "
                     "waits for their approval before anything is saved.",
    {"repo": _p("owner/name or a github.com link"), "ref": _p("Branch, tag or commit (optional)"),
     "names": {"type": "array", "items": {"type": "string"}, "description": "Only these skills (optional)"}},
    ["repo"]))
OUTSIDE_TOOLS.add("import_skills")
TOOL_GROUPS["skill_import"] = ["import_skills"]
TOOL_TRIGGERS["skill_import"] = re.compile(r"\bimport\b.{0,30}\bskills?\b|\bskills?\b.{0,30}\b(github|repo)", re.I)


def _skill_import_routes(routes, cfg, chats):
    @routes.add("GET", "/skills/imports")
    def get_skill_imports(self, path, m):
        return self.send_json(200, skill_imports_status())

    @routes.add("POST", "/skills/imports")   # {repo, ref?, names?} or {repo, check_update: true}
    def post_skill_imports(self, path, m):
        try:
            d = json.loads(self.read_body(100_000) or b"{}")
            if d.get("check_update"):
                return self.send_json(200, skill_import_check_update(_repo({"repo": d.get("repo")})))
            return self.send_json(200, skill_import_request(d.get("repo"), d.get("ref") or "", d.get("names") or None))
        except (ValueError, RuntimeError, urllib.error.URLError, OSError) as e:
            return self.send_json(400, {"error": str(e)})


EXTRA_ROUTES.append(_skill_import_routes)
