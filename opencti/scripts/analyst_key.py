#!/usr/bin/env python3
"""Create a read-only OpenCTI account for the analyst's tools and put its API token in secrets/analyst.env.

Usage:
    python3 -I scripts/analyst_key.py [--renew]

For a client that only reads OpenCTI, such as a cti-team workspace: it should not work with the
administrator's token. OpenCTI must be running (`make up`). The work is done inside the
`opencti-platform` container, with the administrator's token it already holds in its
environment, so this script reads no secret:
  1. creates the role `Analyst (read only)` with four capabilities: use an API token, access
     the knowledge, access the dashboards, access the investigations. Nothing that creates,
     updates, deletes, imports or administers;
  2. creates the group `Analysts (read only)` with that role, allowed to see every marking
     (TLP, PAP), present and future, and with a maximum confidence of 100;
  3. creates the service account `analyst` in that group only. A service account has no
     password and cannot open the web interface;
  4. creates an API token named `cti-team-analyst` (an older token of that name is revoked);
  5. writes the token into secrets/analyst.env (mode 600). The token is never printed.

The last step is yours: copy the OPENCTI_TOKEN line of that file to the client. For a cti-team
workspace, into its secrets/cti-team.env, with OPENCTI_URL set to this server.

An investigation is private to its author: the analyst's token reads one only after it was shared
with the group or the user, in the web interface.

A file that already holds a token is kept, unless --renew is given.
Exit codes: 0 token present, 1 OpenCTI refused or is not running, 2 usage.
"""
import argparse
import os
import subprocess
import sys
from pathlib import Path

STACK = Path(__file__).resolve().parents[1]
TARGET = STACK / "secrets" / "analyst.env"
KEY_VARIABLE = "OPENCTI_TOKEN"
# The same environment files as the Makefile: they give the stack its name.
COMPOSE = ["docker", "compose", "--env-file", "secrets/opencti.env", "--env-file", ".env"]

# Runs inside the opencti-platform container (Node). Prints "NOTE <text>" lines, then one last
# line: "KEY <token>" or "ERROR <reason>".
IN_CONTAINER = r'''
const ENDPOINT = "http://127.0.0.1:8080/graphql";
const ROLE = "Analyst (read only)";
const GROUP = "Analysts (read only)";
const USER = "analyst";
const EMAIL = "analyst@opencti.local";
const TOKEN_NAME = "cti-team-analyst";
// Use a token, read the knowledge, the dashboards and the investigations. Nothing that writes.
const CAPABILITIES = ["APIACCESS_USETOKEN", "KNOWLEDGE", "EXPLORE", "INVESTIGATION"];

async function call(query, variables) {
  const response = await fetch(ENDPOINT, {
    method: "POST",
    headers: { "Content-Type": "application/json", Authorization: "Bearer " + process.env.APP__ADMIN__TOKEN },
    body: JSON.stringify({ query, variables: variables || {} }),
  });
  const body = await response.json().catch(() => ({}));
  if (!response.ok || body.errors) {
    const reason = body.errors ? body.errors.map((error) => error.message).join("; ") : "HTTP " + response.status;
    throw new Error(reason);
  }
  return body.data;
}

const nodes = (connection) => ((connection || {}).edges || []).map((edge) => edge.node);

async function main() {
  // 1. The role and its capabilities.
  let data = await call("query($n: String) { roles(search: $n) { edges { node { id name capabilities { id name } } } } }", { n: ROLE });
  let role = nodes(data.roles).find((item) => item.name === ROLE);
  if (!role) {
    data = await call("mutation($i: RoleAddInput!) { roleAdd(input: $i) { id name capabilities { id name } } }",
      { i: { name: ROLE, description: "Read-only access for the analyst's tools (make analyst-key)" } });
    role = data.roleAdd;
  }
  data = await call("query { capabilities(first: 500) { edges { node { id name } } } }");
  const known = Object.fromEntries(nodes(data.capabilities).map((item) => [item.name, item.id]));
  const held = (role.capabilities || []).map((item) => item.name);
  const extra = held.filter((name) => !CAPABILITIES.includes(name));
  if (extra.length) console.log("NOTE the role " + ROLE + " also holds " + extra.join(", ") + ": added by hand, left as it is");
  for (const name of CAPABILITIES) {
    if (!known[name]) throw new Error("this OpenCTI has no capability " + name);
    if (held.includes(name)) continue;
    await call("mutation($id: ID!, $i: InternalRelationshipAddInput!) { roleEdit(id: $id) { relationAdd(input: $i) { id } } }",
      { id: role.id, i: { toId: known[name], relationship_type: "has-capability" } });
  }

  // 2. The group: that role, every marking.
  data = await call("query($n: String) { groups(search: $n) { edges { node { id name roles { edges { node { id } } } allowed_marking { id } } } } }", { n: GROUP });
  let group = nodes(data.groups).find((item) => item.name === GROUP);
  if (!group) {
    data = await call("mutation($i: GroupAddInput!) { groupAdd(input: $i) { id name roles { edges { node { id } } } allowed_marking { id } } }",
      { i: { name: GROUP, description: "Read-only access for the analyst's tools (make analyst-key)", default_assignation: false,
             auto_new_marking: true, group_confidence_level: { max_confidence: 100, overrides: [] } } });
    group = data.groupAdd;
  }
  const relate = "mutation($id: ID!, $i: InternalRelationshipAddInput!) { groupEdit(id: $id) { relationAdd(input: $i) { id } } }";
  if (!nodes(group.roles).some((item) => item.id === role.id)) {
    await call(relate, { id: group.id, i: { toId: role.id, relationship_type: "has-role" } });
  }
  data = await call("query { markingDefinitions(first: 500) { edges { node { id } } } }");
  const allowed = (group.allowed_marking || []).map((item) => item.id);
  for (const marking of nodes(data.markingDefinitions)) {
    if (allowed.includes(marking.id)) continue;
    await call(relate, { id: group.id, i: { toId: marking.id, relationship_type: "accesses-to" } });
  }

  // 3. The service account, in that group only.
  const read = "id name user_email groups { edges { node { id name } } } api_tokens { id name }";
  data = await call("query($n: String) { users(search: $n) { edges { node { " + read + " } } } }", { n: EMAIL });
  let user = nodes(data.users).find((item) => item.user_email === EMAIL);
  if (!user) {
    data = await call("mutation($i: UserAddInput!) { userAdd(input: $i) { " + read + " } }",
      { i: { name: USER, user_email: EMAIL, description: "Analyst tools (cti-team), created by make analyst-key",
             groups: [group.id], prevent_default_groups: true, user_service_account: true } });
    user = data.userAdd;
  }
  const groups = nodes(user.groups);
  if (!groups.some((item) => item.id === group.id)) {
    await call("mutation($id: ID!, $i: InternalRelationshipAddInput!) { userEdit(id: $id) { relationAdd(input: $i) { id } } }",
      { id: user.id, i: { toId: group.id, relationship_type: "member-of" } });
  }
  const others = groups.filter((item) => item.id !== group.id).map((item) => item.name);
  if (others.length) console.log("NOTE the user " + USER + " is also in " + others.join(", ") + ": it may hold more than read access");

  // 4. The token.
  for (const token of user.api_tokens || []) {
    if (token.name !== TOKEN_NAME) continue;
    await call("mutation($u: ID!, $id: ID!) { userAdminTokenRevoke(userId: $u, id: $id) }", { u: user.id, id: token.id });
  }
  data = await call("mutation($u: ID!, $i: UserTokenAddInput!) { userAdminTokenAdd(userId: $u, input: $i) { plaintext_token } }",
    { u: user.id, i: { name: TOKEN_NAME, duration: "UNLIMITED" } });
  return data.userAdminTokenAdd.plaintext_token;
}

main().then((token) => console.log("KEY " + token), (error) => console.log("ERROR " + error.message));
'''


def has_key() -> bool:
    if not TARGET.is_file():
        return False
    for line in TARGET.read_text(encoding="utf-8").splitlines():
        name, separator, value = line.partition("=")
        if separator and name.strip() == KEY_VARIABLE and value.strip():
            return True
    return False


def write_key(key: str) -> None:
    """Replace the token line (or add it), keep the rest, mode 600, atomically."""
    lines = TARGET.read_text(encoding="utf-8").splitlines() if TARGET.is_file() else []
    lines = [line for line in lines if line.partition("=")[0].strip() != KEY_VARIABLE]
    lines.append(f"{KEY_VARIABLE}={key}")
    TARGET.parent.mkdir(mode=0o700, exist_ok=True)
    temporary = TARGET.with_name(TARGET.name + ".new")
    descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
        handle.write("\n".join(lines) + "\n")
    os.replace(temporary, TARGET)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--renew", action="store_true", help="replace a token that is already in secrets/analyst.env")
    arguments = parser.parse_args()
    if has_key() and not arguments.renew:
        print(f"kept     {TARGET} (it holds a token)")
        return 0
    result = subprocess.run(
        [*COMPOSE, "exec", "-T", "opencti-platform", "node", "-e", IN_CONTAINER],
        cwd=STACK, capture_output=True, text=True, timeout=180,
    )
    lines = result.stdout.strip().splitlines()
    answer = lines[-1] if lines else ""
    for line in lines[:-1]:
        if line.startswith("NOTE "):
            print(f"note     {line[5:]}")
    if answer.startswith("KEY ") and len(answer) > 4:
        write_key(answer[4:])
        print(f"created  the OpenCTI service account analyst (read only), its role, its group and an API token in {TARGET} "
              "(mode 600)")
        print("next     copy its OPENCTI_TOKEN line to the client (a cti-team workspace: secrets/cti-team.env)")
        return 0
    reason = answer[6:] if answer.startswith("ERROR ") else "OpenCTI is not running or did not answer: run 'make up' first"
    print(f"error: {reason}", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
