"""The desktop web chat in a real browser: it loads without script errors, gets its modes from the server, draws
line icons, and the documents panel opens, edits and saves. Needs Playwright with Chromium (skipped otherwise)."""
import os
import shutil
import time

from helpers import check, done, fake_model, start_hub

try:
    from playwright.sync_api import sync_playwright
except ImportError:
    print("SKIPPED: Playwright isn't installed")
    raise SystemExit(0)

fl = fake_model(18996, 8192)
h, web, tmp, port = start_hub(llama="http://127.0.0.1:18996")
now = int(time.time() * 1000)
h.CHATS.sync(0, [{"id": "cU", "title": "Novel", "created_at": now, "updated_at": now, "mode": "writer"}],
             [{"id": "u1", "conv_id": "cU", "role": "user", "text": "Draft chapter 1 in a document", "created_at": now, "updated_at": now}])
r, s = h.run_server_tool("document", {"conversation_id": "cU", "action": "create", "title": "The Long Orbit",
                                      "content": "# Chapter 1: Launch\nThe rocket rose.\n\n# Chapter 2: Drift\nSilence."})
h.CHATS.sync(0, [], [{"id": "t1", "conv_id": "cU", "role": "tool", "text": "✓ " + s, "created_at": now + 1, "updated_at": now + 1},
                     {"id": "t2", "conv_id": "cU", "role": "tool", "text": "✓ Timer started: 5m\n[[button:Cancel timer|cancel_timer|{}]]",
                      "created_at": now + 1, "updated_at": now + 1},
                     {"id": "a1", "conv_id": "cU", "role": "assistant", "text": f"Chapter 1 is beside the chat [doc:{r['doc']}].",
                      "created_at": now + 2, "updated_at": now + 2}])
chrome = os.environ.get("STELLAI_TEST_CHROME") or shutil.which("google-chrome") or shutil.which("chromium") or None
with sync_playwright() as p:
    b = p.chromium.launch(executable_path=chrome, args=["--no-sandbox"]) if chrome else p.chromium.launch()
    pg = b.new_page(viewport={"width": 1400, "height": 820})
    errors = []
    pg.on("pageerror", lambda e: errors.append(str(e)))
    pg.add_init_script('localStorage.setItem("stellai.key", JSON.stringify("s")); localStorage.setItem("stellai.current", JSON.stringify("cU"));')
    pg.goto(f"http://127.0.0.1:{port}/chat")
    pg.wait_for_timeout(2500)
    check(not errors, "no script errors", errors)
    # the first run: a welcome (0.44); "Skip" closes it for good
    check(pg.locator("#welDlg").count() == 1 and "what to expect on this computer" in pg.inner_text(".dialog").lower(),
          "the first run opens the welcome, with what to expect from the hardware", pg.inner_text("body")[:1500])
    pg.click("#skip")
    pg.wait_for_timeout(500)
    check(pg.locator("#welDlg").count() == 0 and h.welcome_state()["done"], "Skip closes it and the server remembers")
    check(pg.locator("svg.li").count() > 10, "line icons are drawn")
    body = pg.inner_text("#msgs") if pg.locator("#msgs").count() else pg.inner_text("body")
    check("Timer started" in body and "[[button" not in body, "the phone's Cancel/Undo marker isn't shown on the desktop")
    pg.click("#modeChip")
    pg.wait_for_timeout(300)
    names = pg.locator(".pick").all_inner_texts()
    check(any("Programmer" in n for n in names) and any("PCB Designer" in n for n in names), "modes come from the server", names)
    pg.keyboard.press("Escape")
    pg.goto(f"http://127.0.0.1:{port}/chat")
    pg.wait_for_timeout(2000)
    pg.click(".docref >> nth=0")
    pg.wait_for_timeout(800)
    check(pg.is_visible("#docs") and "Chapter 1: Launch" in pg.inner_text("#docBody"), "the document opens beside the chat")
    pg.click("#docEdit")
    pg.fill("#docText", pg.input_value("#docText") + "\n\nThe end, for now.")
    pg.click("#docEdit")
    pg.wait_for_timeout(800)
    check(pg.inner_text("#docInfo").startswith("v2"), "saving makes v2", pg.inner_text("#docInfo"))
    check(not errors, "still no script errors", errors)
    h.set_hub_language("es")
    pg.goto(f"http://127.0.0.1:{port}/chat")
    pg.wait_for_timeout(2000)
    check(pg.inner_text("#openSettings").strip().endswith("Ajustes") and pg.get_attribute("#attach", "title") == "Añadir una foto",
          "in Spanish, the menus are Spanish", pg.inner_text("#openSettings"))
    check("Timer started" in pg.inner_text("#msgs"), "but the chat itself is left as it is")
    pg.click("#openSettings")
    pg.wait_for_timeout(600)
    check("Informar de un error" in pg.inner_text(".dialog"), "dialogs are translated as they open")
    pg.click("#bugBtn")
    pg.wait_for_timeout(400)
    check(pg.locator("#bugText").count() == 1 and "¿Qué pasó?" in pg.inner_text(".dialog"), "the bug report opens, in Spanish")
    pg.keyboard.press("Escape")
    pg.evaluate("document.querySelectorAll('.overlay').forEach(o => o.remove())")
    h.set_hub_language("en")
    pg.goto(f"http://127.0.0.1:{port}/chat")
    pg.wait_for_timeout(1500)
    check(not errors, "no script errors in another language either", errors)
    # a message goes to the server, which runs the reply (with a tool) and streams it back
    if pg.is_visible("#docClose"):
        pg.click("#docClose")
    pg.fill("#input", "please calc six times seven")
    pg.keyboard.press("Enter")
    for _ in range(100):   # (the page's security rules don't allow Playwright's wait_for_function)
        body = pg.inner_text("#wrap")
        if "Done:" in body:
            break
        pg.wait_for_timeout(200)
    check("6*7 = 42" in body and "Done:" in body, "the server runs the reply and the page shows it", body[-300:])
    rows = h.CHATS.db.execute("SELECT role FROM messages WHERE conv_id='cU' AND deleted=0 ORDER BY created_at").fetchall()
    check([r[0] for r in rows][-3:] == ["user", "tool", "assistant"], "the message and reply are saved on the server", rows)
    check(not errors, "no script errors while replying", errors)
    # 0.40: the new settings dialogs open, and the inbox answers an approval
    for btn, words in (("#mcpBtn", "REA (reverse engineering)"), ("#setupBtn", "Ghidra"), ("#featBtn", "Game detect mode"),
                       ("#tlBtn", "Activity timeline"), ("#gameBtn", "Game detect mode"), ("#foBtn", "Backup servers"),
                       ("#homeBtn", "Home Assistant"), ("#briefBtn", "Morning briefing"), ("#monBtn", "Monitors"),
                       ("#enBtn", "Energy"), ("#learnBtn", "Learning from history"), ("#keepBtn", "Keep records"),
                       ("#peopleBtn", "People and voice ID"), ("#mailBtn", "Email and calendar"),
                       ("#secBtn", "Security and devices"), ("#trainBtn", "Personality training"),
                       ("#dataBtn", "Backups off-site"), ("#probBtn", "Problems"), ("#hwBtn", "Hardware"),
                       ("#scrBtn", "Screens"), ("#crewBtn", "Crew host address"), ("#sitesBtn", "Recent visits"),
                       ("#seedBtn", "Recent replies"), ("#pcBtn", "Add a computer"), ("#intBtn", "Find programs on my network")):
        pg.keyboard.press("Escape")
        pg.evaluate("document.querySelectorAll('.overlay').forEach(o => o.remove())")
        pg.click("#openSettings")
        pg.wait_for_timeout(400)
        pg.click(btn)
        txt = ""
        for _ in range(25):      # some dialogs fill in from the server: wait up to 5 s (GitHub's runners are slower)
            pg.wait_for_timeout(200)
            txt = pg.inner_text(".dialog") if pg.locator(".dialog").count() else ""
            if words in txt:
                break
        check(words in txt, f"Settings → {btn} opens", txt[:200])
    pg.evaluate("document.querySelectorAll('.overlay').forEach(o => o.remove())")
    aid = h.approval_request("tool", "Commit the fix to a/b", "Files: main.py", tool="github_commit", risk="high", wait=60)
    pg.click("#openInbox")
    pg.wait_for_timeout(800)
    check("Commit the fix to a/b" in pg.inner_text(".dialog"), "the inbox lists what's waiting")
    pg.click(f"[data-yes='{aid}']")
    pg.wait_for_timeout(800)
    check(h.approvals_list("all")[0]["status"] == "approved", "and Approve answers it", h.approvals_list("all")[:1])
    pg.evaluate("document.querySelectorAll('.overlay').forEach(o => o.remove())")
    pg.click("#privChip")
    pg.wait_for_timeout(600)
    check(h.chat_private("cU"), "the lock chip makes the open chat private", h.private_chats())
    # what a TV shows when Stella puts something on it (0.45)
    pg.evaluate("showOpen({kind: 'chart', title: 'Watts', labels: ['a', 'b'], series: [{name: 's', values: [1, 2]}], chart_type: 'line'})")
    pg.wait_for_timeout(300)
    check(pg.locator("#showLayer canvas").count() == 1 and "Watts" in pg.inner_text("#showLayer"), "a chart fills the screen")
    pg.evaluate("showOpen({kind: 'text', title: 'Note', text: '# Dinner at 7'})")
    check(pg.locator("#showLayer h1, #showLayer h2, #showLayer h3").count() >= 1, "text is shown as Markdown")
    pg.click("#showX")
    check(pg.locator("#showLayer").count() == 0, "and it closes back to Stella")
    check(not errors, "no script errors in the new dialogs", errors)
    b.close()
fl.terminate()
check(h.CHATS.doc(r["doc"])["text"].endswith("The end, for now.") and h.CHATS.doc(r["doc"])["versions"][0]["by"] == "user",
      "the edit reached the server")
web.server_close()
done()
