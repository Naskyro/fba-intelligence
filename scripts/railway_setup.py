"""Railway automated setup — opens browser, waits for login, then sets up everything via API."""
import sys, json, time
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

keepa_key = ""
for line in (REPO / ".env").read_text().splitlines():
    if line.startswith("KEEPA_API_KEY="):
        keepa_key = line.split("=", 1)[1].strip()

ENV_VARS = {
    "KEEPA_API_KEY":      keepa_key,
    "KEEPA_LIVE_MODE":    "true",
    "KEEPA_PLAN_RATE":    "20",
    "KEEPA_TOKEN_BUDGET": "500",
}
GITHUB_REPO  = "Naskyro/fba-intelligence"
PROJECT_NAME = "fba-intelligence"


def gql(page, query, variables=None):
    return page.evaluate(f"""
        async () => {{
            const r = await fetch("https://backboard.railway.com/graphql/v2", {{
                method: "POST",
                credentials: "include",
                headers: {{"Content-Type":"application/json"}},
                body: JSON.stringify({{
                    query: {json.dumps(query)},
                    variables: {json.dumps(variables or {})},
                }}),
            }});
            return r.json();
        }}
    """)


def wait_for_login(page):
    print("\n>>> Browser is open. Log in with GitHub if needed.")
    print("    Once you see the Railway dashboard, the script continues automatically.\n")
    for _ in range(180):
        time.sleep(2)
        url = page.url
        if ("railway.com" in url or "railway.app" in url) and \
           "login" not in url and "oauth" not in url and "github" not in url:
            print(f"    Detected dashboard: {url}")
            return True
    return False


def main():
    from playwright.sync_api import sync_playwright
    from playwright_stealth import Stealth

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=False, slow_mo=150)
        ctx  = browser.new_context(viewport={"width":1366,"height":900})
        page = ctx.new_page()
        Stealth().apply_stealth_sync(page)

        # Navigate to Railway dashboard directly
        print("[1] Opening Railway...")
        page.goto("https://railway.com/dashboard", wait_until="domcontentloaded", timeout=30000)
        time.sleep(3)

        # If redirected to login, try clicking GitHub button
        if "login" in page.url or "oauth" in page.url:
            print("    Not logged in — trying GitHub login...")
            try:
                page.get_by_text("GitHub", exact=False).first.click(timeout=5000)
            except Exception:
                print("    Please click 'Continue with GitHub' in the browser")

        if not wait_for_login(page):
            print("Timed out. Closing.")
            browser.close()
            return

        time.sleep(3)

        # Test API
        print("\n[2] Testing Railway API...")
        me = gql(page, "{ me { id name email } }")
        user = (me or {}).get("data", {}).get("me", {})
        if not user:
            print("    API not reachable:", json.dumps(me)[:150])
            browser.close()
            return
        print(f"    Logged in as: {user.get('name')} ({user.get('email')})")

        # Find existing project
        print(f"\n[3] Looking for project '{PROJECT_NAME}'...")
        resp = gql(page, "{ me { projects { edges { node { id name } } } } }")
        projects = (resp or {}).get("data",{}).get("me",{}).get("projects",{}).get("edges",[])
        project = next((e["node"] for e in projects if e["node"]["name"] == PROJECT_NAME), None)

        if project:
            print(f"    Found existing project: {project['id']}")
        else:
            print(f"    Creating project '{PROJECT_NAME}'...")
            r = gql(page, """
                mutation($name:String!){projectCreate(input:{name:$name}){id name}}
            """, {"name": PROJECT_NAME})
            project = (r or {}).get("data",{}).get("projectCreate",{})
            print(f"    Created: {project.get('id')}")

        project_id = project["id"]

        # Get environment ID
        resp = gql(page, """
            query($id:String!){project(id:$id){environments{edges{node{id name}}}}}
        """, {"id": project_id})
        envs   = (resp or {}).get("data",{}).get("project",{}).get("environments",{}).get("edges",[])
        env_id = envs[0]["node"]["id"] if envs else None
        print(f"\n[4] Environment: {envs[0]['node']['name'] if envs else '?'} ({env_id})")

        # List existing services
        resp = gql(page, """
            query($id:String!){project(id:$id){services{edges{node{id name}}}}}
        """, {"id": project_id})
        svcs     = (resp or {}).get("data",{}).get("project",{}).get("services",{}).get("edges",[])
        svc_names= [e["node"]["name"] for e in svcs]
        print(f"    Existing services: {svc_names}")

        # Create web service if not exists
        web_svc = next((e["node"] for e in svcs if e["node"]["name"] == "web"), None)
        if not web_svc:
            print("\n[5] Creating web service from GitHub repo...")
            r = gql(page, """
                mutation($pid:String!,$name:String!,$src:ServiceSourceInput!){
                  serviceCreate(input:{projectId:$pid,name:$name,source:$src}){id name}
                }
            """, {"pid": project_id, "name": "web", "src": {"repo": GITHUB_REPO}})
            web_svc = (r or {}).get("data",{}).get("serviceCreate",{})
            print(f"    Web service: {web_svc}")
        else:
            print(f"\n[5] Web service already exists: {web_svc['id']}")

        web_id = (web_svc or {}).get("id")

        # Add PostgreSQL plugin
        print("\n[6] Adding PostgreSQL...")
        r = gql(page, """
            mutation($pid:String!){pluginCreate(input:{projectId:$pid,name:"postgresql"}){id name}}
        """, {"pid": project_id})
        db = (r or {}).get("data",{}).get("pluginCreate",{})
        print(f"    DB: {db}")

        # Set env vars on web service
        if web_id and env_id:
            print("\n[7] Setting environment variables on web service...")
            for k, v in ENV_VARS.items():
                r = gql(page, """
                    mutation($sid:String!,$eid:String!,$n:String!,$v:String!){
                      variableUpsert(input:{serviceId:$sid,environmentId:$eid,name:$n,value:$v})
                    }
                """, {"sid": web_id, "eid": env_id, "n": k, "v": v})
                ok = (r or {}).get("data",{}).get("variableUpsert", False)
                print(f"    {k}: {'OK' if ok else r}")

        # Create daily-runner service
        cron_svc = next((e["node"] for e in svcs if e["node"]["name"] == "daily-runner"), None)
        if not cron_svc:
            print("\n[8] Creating daily-runner cron service...")
            r = gql(page, """
                mutation($pid:String!,$name:String!,$src:ServiceSourceInput!){
                  serviceCreate(input:{projectId:$pid,name:$name,source:$src}){id name}
                }
            """, {"pid": project_id, "name": "daily-runner", "src": {"repo": GITHUB_REPO}})
            cron_svc = (r or {}).get("data",{}).get("serviceCreate",{})
            print(f"    Cron service: {cron_svc}")
        else:
            print(f"\n[8] Cron service already exists: {cron_svc['id']}")

        cron_id = (cron_svc or {}).get("id")

        # Set env vars + cron command on daily-runner
        if cron_id and env_id:
            print("\n[9] Configuring daily-runner env vars...")
            all_cron_vars = {**ENV_VARS, "RAILWAY_CRON_SCHEDULE": "0 8 * * *"}
            for k, v in all_cron_vars.items():
                r = gql(page, """
                    mutation($sid:String!,$eid:String!,$n:String!,$v:String!){
                      variableUpsert(input:{serviceId:$sid,environmentId:$eid,name:$n,value:$v})
                    }
                """, {"sid": cron_id, "eid": env_id, "n": k, "v": v})
                ok = (r or {}).get("data",{}).get("variableUpsert", False)
                print(f"    {k}: {'OK' if ok else r}")

        print(f"\n=== DONE ===")
        print(f"Railway project: https://railway.com/project/{project_id}")
        print("Keeping browser open for 90s so you can review...")
        time.sleep(90)
        browser.close()


if __name__ == "__main__":
    main()
