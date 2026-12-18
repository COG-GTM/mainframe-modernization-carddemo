"""Drive every screen of the running web UI in Chrome, run axe-core on each state, and
fail on console errors or serious/critical accessibility violations.

  CARDDEMO_URL=http://127.0.0.1:8000 AXE_JS=/path/to/axe.min.js \
  CARDDEMO_ADMIN_PASSWORD=... CARDDEMO_USER_PASSWORD=... python tools/ui_check.py
"""

from __future__ import annotations

import os
import shutil
import sys

from playwright.sync_api import sync_playwright

URL = os.environ.get("CARDDEMO_URL", "http://127.0.0.1:8000")
AXE = os.environ["AXE_JS"]
results: list[tuple[str, str, int, str]] = []
console_errors: list[str] = []


def check(page, label: str) -> None:
    page.wait_for_timeout(150)
    page.add_script_tag(path=AXE)
    found = page.evaluate(
        "async () => (await axe.run(document, {runOnly: "
        "['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'best-practice']})).violations"
        ".filter(v => ['serious', 'critical'].includes(v.impact))"
        ".map(v => v.id + ': ' + v.nodes.length)"
    )
    title = page.inner_text("#title")
    msg = (page.inner_text("#error") + " " + page.inner_text("#info")).strip()
    results.append((label, title, len(found), msg))
    print(f"{label:<34} {title:<28} axe={found or 0} msg={msg!r}")


def submit(page, fields: dict[str, str] | None = None, key: str = "Enter") -> None:
    for name, value in (fields or {}).items():
        page.fill(f"#f-{name}", value)
    with page.expect_response(lambda r: "/api/terminal/" in r.url):
        if key == "Enter":
            page.locator("#screen button[type=submit]").click()
        else:
            page.keyboard.press(key)


def menu(page, option: str) -> None:
    submit(page, {"OPTION": option})


def main() -> int:
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=shutil.which("google-chrome"), headless=True)
        page = browser.new_context(bypass_csp=True).new_page()
        messages: list = []
        page.on("console", lambda m: messages.append(m))
        page.on("pageerror", lambda e: messages.append(e))
        page.goto(URL)
        page.wait_for_selector("#f-USERID")
        check(page, "sign-on")
        submit(page)
        check(page, "sign-on: required user id")
        submit(page, {"USERID": "TEST-USR", "PASSWD": "wrong"})
        check(page, "sign-on: wrong password")
        submit(page, {"USERID": "TEST-USR", "PASSWD": os.environ["CARDDEMO_USER_PASSWORD"]})
        check(page, "main menu")
        menu(page, "1")
        check(page, "account view")
        submit(page, {"ACCTSID": "00000000001"})
        check(page, "account view: found")
        submit(page, {"ACCTSID": "99999999999"})
        check(page, "account view: not found")
        submit(page, key="F3")
        menu(page, "2")
        submit(page, {"ACCTSID": "00000000001"})
        check(page, "account update: fetched")
        submit(page, key="F3")
        menu(page, "3")
        check(page, "card list: page 1")
        submit(page, key="F8")
        check(page, "card list: page 2")
        submit(page, key="F3")
        menu(page, "4")
        submit(page, {"ACCTSID": "00000000050", "CARDSID": "0500024453765740"})
        check(page, "card view")
        submit(page, key="F3")
        menu(page, "5")
        submit(page, {"ACCTSID": "00000000050", "CARDSID": "0500024453765740"})
        check(page, "card update: fetched")
        submit(page, key="F3")
        menu(page, "6")
        check(page, "transaction list")
        submit(page, key="F8")
        check(page, "transaction list: page 2")
        submit(page, key="F3")
        menu(page, "7")
        check(page, "transaction view")
        submit(page, key="F3")
        menu(page, "8")
        submit(page)
        check(page, "transaction add: required")
        submit(page, key="F3")
        menu(page, "9")
        check(page, "transaction reports")
        submit(page, key="F3")
        menu(page, "10")
        submit(page, {"ACTIDIN": "00000000001"})
        check(page, "bill payment: balance")
        submit(page, key="F3")
        submit(page, key="F3")
        check(page, "back at sign-on")
        submit(page, {"USERID": "TEST-ADM", "PASSWD": os.environ["CARDDEMO_ADMIN_PASSWORD"]})
        check(page, "admin menu")
        for opt, label in (
            ("1", "user list"),
            ("2", "user add"),
            ("3", "user update"),
            ("4", "user delete"),
        ):
            menu(page, opt)
            check(page, label)
            submit(page, key="F3")
        browser.close()
    console_errors.extend(str(m) for m in messages if not hasattr(m, "type") or m.type == "error")
    bad = [r for r in results if r[2]]
    print(
        f"\n{len(results)} screens/states, {len(bad)} with serious/critical axe violations, "
        f"{len(console_errors)} console errors {console_errors}"
    )
    return 1 if bad or console_errors else 0


if __name__ == "__main__":
    sys.exit(main())
