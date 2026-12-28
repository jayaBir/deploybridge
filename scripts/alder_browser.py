"""Exercise real browser controls against the isolated CI regional simulator."""

import json
import os
import subprocess
import sys
import time
from pathlib import Path
from urllib.error import URLError
from urllib.request import Request, urlopen

HOST = "http://127.0.0.1:9515"
URL = "http://127.0.0.1:18158/dashboard"


def call(path, payload=None, method=None):
    req = Request(
        HOST + path,
        data=None if payload is None else json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"},
        method=method,
    )
    with urlopen(req, timeout=20) as response:
        return json.load(response)["value"]


def wait(predicate, description):
    for _ in range(100):
        try:
            if predicate():
                return
        except URLError:
            pass
        time.sleep(0.25)
    raise RuntimeError(description)


def walkthrough(session):
    def js(script, *args):
        return call(session + "/execute/sync", dict(script=script, args=args))

    def contains(label):
        return js("return document.body.innerText.includes(arguments[0])", label)

    def click(label):
        js(
            "Array.from(document.querySelectorAll('button')).find(b=>b.textContent===arguments[0]).click()",
            label,
        )

    def expect(label):
        wait(lambda: contains(label), "dashboard missing " + label)

    def login(role, seat):
        click("Sign out")
        js("document.querySelector('#key').value=arguments[0]", env["TOKEN_B_" + role])
        click("Load queue")
        expect(seat)
        assert js("return document.querySelector('#key').value.length===0")

    env = dict(
        line.split("=", 1)
        for line in Path(".env").read_text().splitlines()
        if "=" in line
    )
    call(session + "/url", {"url": URL})
    expect("Load queue")
    if sys.argv[1:] == ["--stale"]:
        # The CI stack starts the simulator only after this deterministic race boundary.
        login("MANAGER", "SECURITY")
        js("document.querySelector('summary').click()")
        click("Preview routes")
        expect("gateway_fault")
        click("Enable reviewed revision")
        expect("revision 1")
        login("SOURCE", "ANALYST")
        js(
            """document.querySelector('textarea').value='ticket,depot,time,gateway,carrier,driver\\nINC4000001,S01,'+new Date(Date.now()-5000).toISOString()+',fault,healthy,discard_me'"""
        )
        click("Queue incidents")
        expect("INC4000001")
        for role, seat, status in [
            ("READER", "SUPERVISOR", "Approved by supervisor"),
            ("MANAGER", "SECURITY", "READY"),
        ]:
            login(role, seat)
            click("Approve assignment")
            expect(status)
        login("SOURCE", "ANALYST")
        js(
            """document.querySelector('textarea').value='ticket,depot,time,gateway,carrier,driver\\nINC4000002,N01,'+new Date(Date.now()-5000).toISOString()+',fault,healthy,discard_me'"""
        )
        click("Queue incidents")
        expect("PENDING")
        login("MANAGER", "SECURITY")
        assert contains("Approve assignment") and contains("READY")
        js("document.querySelector('summary').click()")
        click("Preview routes")
        expect("gateway_fault")
        click("Enable reviewed revision")
        expect("revision 2")
        for role, seat in [("MANAGER", "SECURITY"), ("READER", "SUPERVISOR")]:
            login(role, seat)
            assert js("""const cards=[...document.querySelectorAll('article')];
              return cards.length===2 && cards.every(c=>c.innerText.includes('STALE') &&
                c.innerText.includes('Configuration changed') && !c.querySelector('button'))""")
            assert contains("Approved by security, supervisor")
        print("Pending and ready proposals retired without approval controls")
        return
    login("MANAGER", "SECURITY")
    js("document.querySelector('summary').click()")
    click("Preview routes")
    expect("gateway_fault")
    assert contains("OPS-SOUTH") and contains("hold")
    click("Enable reviewed revision")
    expect("revision 3")
    login("SOURCE", "ANALYST")
    assert not contains("Regional onboarding")
    js(
        """document.querySelector('textarea').value='ticket,depot,time,gateway,carrier,driver\\nINC5000001,S01,'+new Date(Date.now()-5000).toISOString()+',fault,healthy,discard_me'"""
    )
    click("Queue incidents")
    expect("INC5000001")
    assert (
        contains("OPS-SOUTH")
        and not contains("Approve assignment")
        and not contains("discard_me")
    )
    login("READER", "SUPERVISOR")
    expect("Approve assignment")
    assert contains("healthy") and not contains("Regional onboarding")
    click("Approve assignment")
    expect("Approved by supervisor")
    assert not contains("Approve assignment")
    login("MANAGER", "SECURITY")
    click("Approve assignment")
    wait(
        lambda: js(
            """return [...document.querySelectorAll('article')].some(c=>
            c.innerText.includes('INC5000001') && c.innerText.includes('Approved by security, supervisor'))"""
        ),
        "Missing current assignment approvals",
    )
    for _ in range(25):
        if contains("Simulated receipt SIM-"):
            break
        time.sleep(1)
        click("Load queue")
        expect("INC5000001")
    assert contains("Simulated receipt SIM-")
    js("document.querySelector('article summary').click()")
    expect("security approved")
    assert contains("supervisor approved")
    click("Sign out")
    assert not contains("INC5000001")
    print("Regional browser walkthrough passed with a simulated receipt")


def main():
    if os.environ.get("GITHUB_ACTIONS") != "true":
        raise SystemExit("CI fixtures only")
    with subprocess.Popen(
        ["chromedriver", "--port=9515"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    ) as driver:
        try:
            wait(lambda: call("/status")["ready"], "ChromeDriver unavailable")
            assert driver.poll() is None
            options = {
                "goog:chromeOptions": {
                    "args": [
                        "--headless=new",
                        "--disable-background-networking",
                        "--disable-dev-shm-usage",
                    ]
                }
            }
            sid = call("/session", {"capabilities": {"alwaysMatch": options}})[
                "sessionId"
            ]
            session = "/session/" + sid
            try:
                walkthrough(session)
            finally:
                call(session, method="DELETE")
        finally:
            driver.terminate()


if __name__ == "__main__":
    main()
