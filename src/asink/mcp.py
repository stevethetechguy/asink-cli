"""MCP servers, which you define once, in [mcp.<name>] sections in ~/.asink/agents.toml: reading and checking them, and
adding them to each tool's settings in your home folder. Never in a project, since a definition starts a program."""

from __future__ import annotations

import copy
import json
import os
import re
import subprocess
from dataclasses import dataclass, field, replace
from pathlib import Path
from urllib.parse import unquote, urlsplit

from .entries import _read_settings, _settings, _settings_text
from .paths import FIRST_TOOLS, GOOSE_PLUGIN, TOOLS, _apply, _check_way, _command, _find_program, _inside, _message, _named, _short, shown, tighten
from .source import FILLS, NEWER, NOT_SHOWN, SERVER, SOURCE, _and, _read_source, _safe, check_tools, has_key, load_config, load_toml, not_yet, parse_sections, random_looking

# Where each tool in config.toml keeps your MCP servers, in your home folder. Both of Grok Build's forms read .cursor/mcp.json.
SERVER_FILES = {
    "claude-code": ".claude.json",
    "codex": ".codex/config.toml",
    "gemini-cli": ".gemini/settings.json",
    "grok-build": ".cursor/mcp.json",
    "antigravity": ".gemini/config/mcp_config.json",
    "qwen-code": ".qwen/settings.json",
    "pi": ".pi/agent/mcp.json",
    "oh-my-pi": ".omp/agent/mcp.json",
    "goose": f"{GOOSE_PLUGIN}/.mcp.json",  # a plugin of asink's own, since Goose's settings are YAML, which Python can't read
    "opencode": ".config/opencode/opencode.jsonc",
    "kilo-code": ".config/kilo/kilo.jsonc",
}
# The other files where these look for servers. They use the servers in all of them, and mix two of one name. asink changes the first
# that's there, as the tools do, but for one that has its servers already. The record calls each of them by its name in SERVER_FILES.
OTHER_FILES = {
    "opencode": (".config/opencode/opencode.json",),
    "kilo-code": (".config/kilo/kilo.json", ".config/kilo/opencode.jsonc", ".config/kilo/opencode.json"),
}
# Those where they only look, from their source: asink changes none, and takes none for its own. The older config.json comes first, and the rest after
# asink's, so a server of the same name there gives its address to asink's, with asink's token. Those in your home folder itself count as a project's do,
# for a folder below it. OpenCode 2.7.0 reads the same, but for config.json, and uses only the last of two servers.
READ_TOO = {
    "opencode": (".config/opencode/config.json", *(f"{folder}{name}" for folder in ("", ".opencode/") for name in ("opencode.jsonc", "opencode.json"))),
    "kilo-code": (
        ".config/kilo/config.json",
        *(f"{folder}{name}" for folder in ("", ".kilocode/", ".kilo/") for name in ("kilo.jsonc", "kilo.json", "opencode.jsonc", "opencode.json")),
    ),
}
LOCAL_ONLY = ("goose",)  # its plugins take only servers with command, and one with url there stops them all
# How each tool's settings name a variable. Codex has fields that hold only names. None: the tool reads none, and would send the
# text as it is, so a server with bearer or headers is an error there. One with env still goes, without it, since a program it
# starts gets the variables it was started with. Tested in Antigravity's CLI 1.6.3 and Goose 1.64.0. If that changes, change this line.
VARIABLES = {
    "claude-code": "${{{}}}", "codex": "{}", "gemini-cli": "${{{}}}", "grok-build": "${{env:{}}}", "antigravity": None, "qwen-code": "${{{}}}",
    "pi": "${{{}}}", "oh-my-pi": "${{{}}}", "goose": None, "opencode": "{{env:{}}}", "kilo-code": "{{env:{}}}",
}
# What asink leaves env out for, since these give a server all the variables they were started with, and would do something with a value in their
# settings: oh-my-pi 19.9.1 runs one that starts with !, and OpenCode 1.19.6 and Kilo Code 7.11.3 stop at one with a ", and print the whole file.
PASSES_ALL = ("antigravity", "goose", "oh-my-pi", "opencode", "kilo-code")
# What else a tool would put something in the place of, in command, args or url. All of them but Codex do so with a $, which is an error anywhere.
FILLED_IN = {
    **dict.fromkeys(("opencode", "kilo-code"), (r"\{(?:env|file):", FILLS)),
    "pi": (r"^~(?![^/\\])", "puts your home folder in the place of a ~, and no other tool does"),
}
# The field for a remote server's address, if it isn't url. In Qwen Code, url is for the older SSE.
ADDRESS = {"antigravity": "serverUrl", "qwen-code": "httpUrl"}
# The fields asink writes, or that would change what they mean, so a different value in one is a change by hand. Any
# other, such as Codex's enabled, is yours or the tool's, and stays.
CODEX_FIELDS = ("command", "args", "env_vars", "url", "bearer_token_env_var", "env_http_headers")
JSON_FIELDS = ("type", "command", "args", "env", "environment", "url", "httpUrl", "serverUrl", "headers")
# Those other settings that fit a program on your machine and a remote server alike, so they stay when one becomes the other.
# Any other goes: Codex doesn't start if a server has one that only fits the other kind, such as env or http_headers. Codex's
# were tried in 0.180.0, which takes a setting it doesn't know without a word, so one that isn't here isn't known to fit.
# Approvals, as in Codex's tools and Gemini CLI's trust, go too, since it's really a new server, and the tool should ask again.
EITHER_KIND = {
    "claude-code": ("timeout", "alwaysLoad"),
    "codex": (
        "enabled", "required", "startup_timeout_sec", "startup_timeout_ms", "tool_timeout_sec", "enabled_tools", "disabled_tools", "scopes",
        "supports_parallel_tool_calls", "startup_readiness", "omit_tools_from", "tool_input_schema_max_bytes",
    ),
    "gemini-cli": ("timeout", "includeTools", "excludeTools", "description"),
    "grok-build": ("disabled",),
    "antigravity": ("disabled", "disabledTools"),
    "qwen-code": ("timeout", "discoveryTimeoutMs", "includeTools", "excludeTools", "description"),
    "pi": ("enabled", "timeout", "protocol", "exposure", "toolExposure", "description"),
    "oh-my-pi": ("enabled", "timeout", "requestIdFormat", "instructions", "platforms"),
    "opencode": ("enabled", "timeout"),
    "kilo-code": ("enabled", "timeout"),
}
# What Codex 0.180.0 refuses on a server with command, and on one with url, besides the fields asink writes. It then doesn't start.
CODEX_REFUSES = {
    "command": ("http_headers", "http_headers_helper", "bearer_token", "oauth_resource", "oauth", "auth"),
    "url": ("env", "cwd", "bearer_token"),
}
# Names Claude Code keeps for its own servers, and refuses.
CLAUDE_RESERVED = ("workspace", "claude-in-chrome", "computer-use")
# What version 2 of OpenCode, and Kilo Code, keep beside the servers, under the same key.
NOT_SERVERS = ("servers", "timeout")
# Variables of its own that Kilo Code 7.11.3 gives no server, and doesn't start with in its settings, in any case.
KILO_REFUSES = ("KILO_SERVER_PASSWORD", "KILO_SERVER_USERNAME", "KILO_BROWSER_BROKER_URL", "KILO_BROWSER_BROKER_TOKEN")
# What each of these makes of a server's name for its tools. Of two servers with the same one, it uses only the first.
NAMED_AS = {"pi": lambda name: name.replace("-", "_"), "oh-my-pi": lambda name: name.replace("-", "_").lower()}
CLAUDE_TIMEOUT = 60  # seconds for each claude mcp command

# What asink wrote in each file, by server. During a sync it holds the old and the new, so one that stops halfway can be
# run again. A server that isn't in it is yours. It names variables, as the settings do, but a secret in a url or args that
# asink didn't recognise would be in it too, so only you can read it.
RECORD = ".asink/mcp.json"

SERVER_FIELDS = ("command", "args", "env", "url", "bearer", "headers", "tools")
VARIABLE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
HEADER_NAME = re.compile(r"[A-Za-z0-9._-]+")
# The end of a name whose value is a secret, once only its letters are left: api_key, X-Api-Key and apiKey are all apikey.
SECRET_NAME = re.compile(
    r"(?:token|secret|password|passwd|passphrase|pwd|signature|jwt|bearer|authorization"
    r"|(?:api|access|secret|private|auth|client|subscription|account)key)$|^(?:sig|pass|pat)$"
)
# Names whose value is a secret in an address or a setting, but often a plain word or a path as an argument: --auth oauth.
SECRET_OR_WORD = re.compile(r"credentials?$|^(?:key|auth)$")
# Name: value, as a header is, after --header= or -H or not. Not an address, a://b. With no space, as in auth-token:latest,
# it's only a header by its name, or after --header or -H.
HEADER = re.compile(r"""(--?[\w-]+=|-H)?["']?([\w-]+)\s*:(?!//)(\s*)\S""")
REAL_HEADER = re.compile(r"(?:proxy-)?authorization|x-.+", re.IGNORECASE)
HEADER_FLAGS = ("--header", "-H")
ASSIGNED = re.compile(r"""([\w.-]+)(?=\s*=\s*["']?[^\s"'=])""")  # NAME=value, as in a query


# Reading [mcp.<name>].


@dataclass(frozen=True)
class Server:
    name: str
    command: str = ""  # or url, never both
    args: tuple[str, ...] = ()
    env: tuple[str, ...] = ()  # names of variables, as in bearer and headers, never their values
    url: str = ""
    bearer: str = ""
    headers: dict[str, str] = field(default_factory=dict)
    tools: tuple[str, ...] = ()  # empty: every tool in config.toml


def load_servers(root: Path) -> list[Server]:
    """The servers in ~/.asink/agents.toml, or an empty list if there's no file, which load_agents reports."""
    text = _read_source(root, SOURCE)
    return [] if text is None else parse_servers(text)


def parse_servers(text: str) -> list[Server]:
    """The servers in an agents file, checked. No error repeats a value, in case it's a key pasted where a name belongs."""
    sections = parse_sections(text, SOURCE).get("mcp", {})
    if not isinstance(sections, dict):
        raise ValueError(f"{SOURCE}: mcp must be [mcp.<name>] sections")
    servers = []
    for name, fields in sections.items():
        where = f"{SOURCE}: [mcp.{_safe(_short(name))}]"
        if has_key(name) or random_looking(name):
            raise ValueError(f"{where}: what looks like a key is where a server's name goes. {NOT_SHOWN}")
        if not _is_name(name):
            raise ValueError(f"{where}: a server's name is letters, digits, hyphens and single underscores between them, and starts with a letter")
        if not isinstance(fields, dict):
            raise ValueError(f"{where}: must be a section, with fields on the lines below it")
        for key in fields:
            if key not in SERVER_FIELDS:
                raise ValueError(f"{where}: unknown field {_safe(key, "'")}. The fields are {', '.join(SERVER_FIELDS)}. {NEWER}")
        if ("command" in fields) == ("url" in fields):
            raise ValueError(f"{where}: needs one of command, for a program on your machine, or url, for a remote server{', not both' if 'url' in fields else ''}")
        kind, others = ("command", ("bearer", "headers")) if "command" in fields else ("url", ("args", "env"))
        for key in others:
            if key in fields:
                raise ValueError(f"{where}: {key} can't go with {kind}. {'Use env for the variables a program gets.' if kind == 'command' else 'It is for a server with command.'}")
        if "command" in fields:
            _check_command(fields["command"], fields.get("args", []), where)
        else:
            _check_url(fields["url"], where)
        _check_variables(fields, where)
        if "tools" in fields:
            check_tools(fields["tools"], where)
        servers.append(Server(
            name, fields.get("command", ""), tuple(fields.get("args", ())), tuple(dict.fromkeys(fields.get("env", ()))),
            fields.get("url", ""), fields.get("bearer", ""), fields.get("headers", {}), tuple(fields.get("tools", ())),
        ))
    return servers


def _is_name(name: str) -> bool:
    """Whether every tool, but for Gemini CLI with _, takes this as a server's name."""
    return bool(SERVER.fullmatch(name)) and name[0].isalpha()


def _check_command(command: object, args: object, where: str) -> None:
    if not isinstance(command, str) or not command.strip() or not command.isprintable():
        raise ValueError(f"{where}: command must be a program's name or path, on one line")
    if not isinstance(args, list) or not all(isinstance(arg, str) and arg.isprintable() for arg in args):
        raise ValueError(f'{where}: args must be a list of text, each on one line, such as ["-y", "some-package"]')
    for key, values in (("command", [command]), ("args", args)):
        if any("$" in value for value in values):
            raise ValueError(f"{where}: {key} has a $, which the tools read differently. List a variable the program needs in env, by name.")
        after_flag = any(  # --api-key, then the key
            re.fullmatch(r"--?[\w.-]+", flag) and _secret_name(flag, argument=True) and value and not value.startswith("-") for flag, value in zip(values, values[1:])
        )
        if after_flag or any(
            _has_secret(value, argument=True) or _secret_header(value, argument=True, before=before) for before, value in zip(["", *values], values)
        ):
            raise ValueError(f"{where}: {key} has what looks like a secret. Keep it in a variable the program reads, and list that variable's name in env. {NOT_SHOWN}")


def _check_url(url: object, where: str) -> None:
    if not isinstance(url, str) or not re.fullmatch(r"[!-~]+", url) or "\\" in url:
        raise ValueError(f"{where}: url must be an address such as https://example.com/mcp, with no spaces. {NOT_SHOWN}")
    if "$" in url:
        raise ValueError(f"{where}: url has a $, which the tools read differently. Name a variable in bearer or headers instead.")
    try:
        parts = urlsplit(url)
        host, _ = parts.hostname, parts.port  # an error for a port that isn't a number
    except ValueError:  # whose text can repeat part of the address
        raise ValueError(f"{where}: url isn't an address asink can read. {NOT_SHOWN}") from None
    rest = url.partition("://")[2].removeprefix(parts.netloc)  # the path, query and fragment, where a key is often the address itself
    if "@" in parts.netloc or _has_secret(url) or random_looking(rest) or random_looking(unquote(rest)):
        raise ValueError(f"{where}: url has what looks like a secret. Keep it in a variable, and name that variable in bearer or headers. {NOT_SHOWN}")
    local = host == "localhost" or host == "::1" or re.fullmatch(r"127(?:\.\d{1,3}){3}", host or "")
    if not host or not (parts.scheme == "https" or parts.scheme == "http" and local):
        raise ValueError(f"{where}: url must start with https://, or with http:// for a server on your own machine, such as http://localhost:8000/mcp")


def _check_variables(fields: dict, where: str) -> None:
    env, headers = fields.get("env", []), fields.get("headers", {})
    if not isinstance(env, list):
        raise ValueError(f'{where}: env must be a list of variables\' names, such as ["GITHUB_TOKEN"], not their values. {NOT_SHOWN}')
    if not isinstance(headers, dict):
        raise ValueError(f'{where}: headers must be a table of headers and variables\' names, such as {{ X-Api-Key = "SEARCH_KEY" }}. {NOT_SHOWN}')
    for key, names in (("env", env), ("bearer", [fields["bearer"]] if "bearer" in fields else []), ("headers", headers.values())):
        if not all(isinstance(name, str) and VARIABLE.fullmatch(name) and not has_key(name) and not random_looking(name) for name in names):
            raise ValueError(
                f"{where}: {key} takes the names of variables, such as GITHUB_TOKEN, never their values. "
                f"A name is letters, digits and underscores, and can't look like a key. {NOT_SHOWN}"
            )
    if not all(HEADER_NAME.fullmatch(name) and not has_key(name) and not random_looking(name) for name in headers):
        raise ValueError(f"{where}: headers has a header name asink can't use. Names are letters, digits, hyphens, dots and underscores. {NOT_SHOWN}")
    folded = [name.lower() for name in headers] + ["authorization"] * ("bearer" in fields)  # which bearer sends
    if len(set(folded)) < len(folded):
        raise ValueError(f"{where}: sends one header twice. A header's name is the same in any case, and bearer sends Authorization.")


def _secret_name(name: str, argument: bool = False) -> bool:
    letters = re.sub(r"[^a-z]", "", name.lower())
    return bool(SECRET_NAME.search(letters) or not argument and SECRET_OR_WORD.search(letters))


def _secret_header(value: str, argument: bool = False, before: str = "") -> bool:
    """Whether text is a header with a secret in it. In an argument, ordinary text can look like one, so there it has to have a
    space, a header's name, or a flag for one. before is the argument before it."""
    if not (found := HEADER.match(value)):
        return False
    flag, name, space = found.groups()
    header = not argument or space or REAL_HEADER.fullmatch(name) or before in HEADER_FLAGS or (flag or "").rstrip("=") in HEADER_FLAGS
    return bool(header) and _secret_name(name, argument)


def _has_secret(value: str, argument: bool = False) -> bool:
    """Whether text holds what looks like a secret: a known kind of key, a password in an address, or a value given
    to a name such as token or api_key. Escapes such as %5F are read too."""
    for text in {value, unquote(value)}:
        if has_key(text) or any(_secret_name(name, argument) for name in ASSIGNED.findall(text)):
            return True
        if re.search(r"://[^/\s?#@]*:[^/\s?#]*@|https?://[^/\s?#]*@", text, re.IGNORECASE):  # ssh://git@host has no secret
            return True
    return False


def check_servers(servers: list[Server], tools: list[str]) -> None:
    """An error if a server goes to a tool that can't take it, naming each and how to fix it, before any file is changed."""
    problems = []
    for server in servers:
        gaps = {tool: gap for tool in _tools_of(server, tools) if (gap := _gap(tool, server))}
        if not gaps:
            continue
        rest = [tool for tool in dict.fromkeys(server.tools or tools) if _takes(tool, server) and not _gap(tool, server)]
        fix = f"Leave {'it' if len(gaps) == 1 else 'them'} out with tools = {json.dumps(rest)}" if rest else ""
        if not all(_gap(tool, replace(server, name="x")) for tool in gaps):  # its name is what's wrong
            fix += ", or rename the server" if fix else "Rename the server"
        problems.append(f"{SOURCE}: [mcp.{server.name}]: {', and '.join(gaps.values())}. {fix or 'Give it another tool, or remove it'}.")
    if problems:
        raise ValueError(" ".join(problems))


def _takes(tool: str, server: Server) -> bool:
    """Whether asink can add this kind of server to a tool. If it can't, that's a note."""
    return tool in SERVER_FILES and not (server.url and tool in LOCAL_ONLY)


def _tools_of(server: Server, tools: list[str]) -> list[str]:
    """The tools in config.toml that a server goes to."""
    return [tool for tool in dict.fromkeys(tools) if _takes(tool, server) and (not server.tools or tool in server.tools)]


def _gap(tool: str, server: Server) -> str | None:
    """Why a tool can't take a server, if it can't."""
    if (server.bearer or server.headers) and VARIABLES[tool] is None:
        return f"{TOOLS[tool][0]} would send a variable's name, not its value, so it can't take a server with bearer or headers"
    if tool == "gemini-cli" and "_" in server.name:
        return "Gemini CLI misreads a server's name with _ in it"
    if tool == "claude-code" and server.name in CLAUDE_RESERVED:
        return f"Claude Code keeps the name {server.name} for itself"
    if tool in OTHER_FILES and server.name in NOT_SERVERS:
        return f"{TOOLS[tool][0]} keeps the name {server.name} for a setting of its own"
    if tool == "kilo-code" and (kept := [name for name in (*server.env, server.bearer, *server.headers.values()) if name.upper() in KILO_REFUSES]):
        return f"Kilo Code keeps {_and(kept)} for itself, and gives no server {'it' if len(kept) == 1 else 'them'}"
    if tool in FILLED_IN and any(re.search(FILLED_IN[tool][0], text) for text in (server.command, *server.args, server.url)):
        return f"{TOOLS[tool][0]} {FILLED_IN[tool][1]}"
    return None


def render_server(tool: str, server: Server) -> dict:
    """A server as a tool's settings hold it, with variables by name only."""
    if tool == "codex":
        entry = {
            "command": server.command, "args": list(server.args), "env_vars": list(server.env),
            "url": server.url, "bearer_token_env_var": server.bearer, "env_http_headers": dict(server.headers),
        }
        return {key: value for key, value in entry.items() if value}
    variable = (VARIABLES[tool] or "").format
    if server.command and tool in OTHER_FILES:
        entry = {"type": "local", "command": [server.command, *server.args]}
    elif server.command:
        entry = {
            "type": "stdio" if tool == "claude-code" else "", "command": server.command,
            "args": list(server.args), "env": {name: variable(name) for name in server.env if tool not in PASSES_ALL},
        }
    else:
        space = " " if tool == "oh-my-pi" else ""  # which runs a header that starts with !, once the value is in it, and doesn't send the space
        headers = {"Authorization": f"Bearer {variable(server.bearer)}"} if server.bearer else {}
        entry = {
            "type": "http" if tool in ("claude-code", "gemini-cli", "oh-my-pi") else "remote" if tool in OTHER_FILES else "", ADDRESS.get(tool, "url"): server.url,
            "headers": headers | {header: space + variable(name) for header, name in server.headers.items()},
        }
    return {key: value for key, value in entry.items() if value}


# Working out what to change.


@dataclass
class FilePlan:
    """What to change in one tool's settings file."""
    rel: str
    entries: dict[str, dict | None]  # each server to write, whole, with the settings you or the tool added, or None to remove it
    added: set[str]  # those that weren't there
    remote: set[str]  # those that were there with an address, which Claude Code may hold a sign-in for
    record: dict[str, list[dict]]  # what the record holds for the file once they're made
    problems: list[str]
    taken: dict[str, list[str]]  # the names of the settings asink takes out of each server, since they don't fit it
    asks: bool = False  # whether asink also has Kilo Code ask before each command, by _new_to_kilo
    text: str | None = None  # the file's new text, or None to remove it, and for Claude Code's, which its own commands change


def _wanted(servers: list[Server], tools: list[str]) -> dict[str, dict[str, dict]]:
    """Each settings file's servers, as asink writes them."""
    wanted: dict[str, dict[str, dict]] = {}
    for server in servers:
        for tool in _tools_of(server, tools):
            wanted.setdefault(SERVER_FILES[tool], {})[server.name] = render_server(tool, server)
    return wanted


def _same(tool: str, there: object, entry: dict) -> bool:
    """Whether a server in a tool's settings is the one asink writes, whatever else is set on it."""
    def value(server: dict, key: str) -> object:
        found = server.get(key)
        return None if found in ("", [], {}) or (key, found) == ("type", "stdio") else found  # the same as left out

    return isinstance(there, dict) and all(value(there, key) == value(entry, key) for key in _fields(tool))


def _extra(tool: str, entry: dict, new: dict | None) -> tuple[dict, list[str]]:
    """The settings on a server that you or the tool added, such as Claude Code's oauth, which stay on an update. Then the names
    of those that don't: all but EITHER_KIND if it's now of the other kind, local or remote, or else any Codex refuses."""
    extra = {key: value for key, value in entry.items() if key not in _fields(tool)}
    if not new:
        return extra, []
    kind = "command" if new.get("command") else "url"
    if bool(entry.get("command")) != (kind == "command"):
        taken = [key for key in extra if key not in EITHER_KIND[tool]]
    else:
        taken = [key for key in extra if tool == "codex" and key in CODEX_REFUSES[kind]]
    return {key: value for key, value in extra.items() if key not in taken}, taken


def _secret_in(value: object, name: str = "") -> bool:
    """Whether a setting, or one inside it, looks like a secret."""
    if isinstance(value, dict):
        return any(_secret_in(item, key) for key, item in value.items())
    if isinstance(value, list):
        return any(_secret_in(item, name) for item in value)
    if not isinstance(value, str) or not value:
        return False
    return _secret_name(name) or _has_secret(value) or _secret_header(value) or bool(re.search(r"\bbearer\s+\S", value, re.IGNORECASE))


def _fields(tool: str) -> tuple[str, ...]:
    return CODEX_FIELDS if tool == "codex" else JSON_FIELDS


def _plan_file(root: Path, tool: str, wanted: dict[str, dict], recorded: dict[str, list[dict]]) -> FilePlan:
    """What to change in one tool's file, from what's in it now, and what's in the way. A file that can't be read is an error."""
    rel, again = _file_used(root, tool, recorded), f"then run {_command(root, 'sync')}"
    raw = _read_file(root, rel)
    servers, elsewhere = _servers_in(raw, tool, rel), _elsewhere(root, tool, rel)
    plan = FilePlan(rel, {}, set(), set(), {}, _taken_for_one(tool, wanted, [name for name in servers if name not in recorded]), {})
    for name in dict.fromkeys([*wanted, *recorded]):
        if name in wanted and name in elsewhere:
            plan.problems.append(
                f"{elsewhere[name][-1][0]} has an MCP server named {name} too, and {TOOLS[tool][0]} would mix it with asink's in {rel}. "
                f"Rename [mcp.{name}] in {SOURCE}, or remove that one, {again}."
            )
            continue
        new, there, ours = wanted.get(name), servers.get(name), recorded.get(name, [])
        if moved := [other for other, server in elsewhere.get(name, []) if name not in servers and any(_same(tool, server, entry) for entry in ours)]:
            plan.problems.append(f"asink added the MCP server {name}, which is now in {moved[0]}, and asink changes only {rel}. Remove it there yourself, {again}.")
            continue
        if name not in servers:
            if new:  # or else asink's own, already gone
                # With the settings Claude Code's had, if a sync stopped after taking it out and before adding it back.
                extra, plan.taken[name] = _extra(tool, ours[-1] if ours else new, new)
                plan.entries[name], plan.record[name] = {**extra, **new}, [new]
                plan.added.add(name)
        elif new and _same(tool, there, new) and not (ours and _extra(tool, there, new)[1]):
            if ours:  # or else yours, and it stays yours
                plan.record[name] = [new]
        elif not ours:
            plan.problems.append(
                f"{rel} already has an MCP server named {name} that asink didn't add, so asink won't overwrite it. "
                f"Rename [mcp.{name}] in {SOURCE}, or remove yours, {again}."
            )
        elif not any(_same(tool, there, entry) for entry in [*ours, *([new] if new else [])]):
            plan.problems.append(
                f"the MCP server {name} in {rel} was changed by hand, so asink won't {'overwrite' if new else 'remove'} it. "
                + (f"Make the change in {SOURCE}, then remove {name} from {rel} and run {_command(root, 'sync')}." if new else f"Remove it yourself, {again}.")
            )
        else:
            extra, plan.taken[name] = _extra(tool, there, new)
            if there.get("url"):
                plan.remote.add(name)
            if new and tool == "claude-code" and _secret_in(extra):  # it would be on claude's command line, which other programs can see
                plan.problems.append(
                    f"the MCP server {name} in {rel} has a setting asink didn't write that looks like a secret, and asink won't pass one to claude. "
                    f"Remove the server with claude mcp remove --scope user {name}, {again}, and add the setting again. {NOT_SHOWN}"
                )
            plan.entries[name] = None if new is None else {**extra, **new}
            if new:
                plan.record[name] = [new]
    if plan.entries and not plan.problems and tool != "claude-code":
        plan.asks = tool == "kilo-code" and _new_to_kilo(root)
        plan.text = _codex_text(raw, plan.entries, rel) if tool == "codex" else _json_text(raw, plan.entries, tool, rel, plan.asks)
    return plan


def _new_to_kilo(root: Path) -> bool:
    """Whether Kilo Code would take you for a new user, whom it asks before each command. Once, at its first start, 7.11.3 allows them all for
    anyone whose settings hold something, which asink's server would be. So asink then writes what a new user has."""
    folder = ".config/kilo"
    if any((root / folder / name).exists() for name in (".bash-permission-migrated", "config")):
        return False
    rels = (SERVER_FILES["kilo-code"], *OTHER_FILES["kilo-code"], f"{folder}/config.json")
    return not any(_json(_read_file(root, rel), rel).keys() - {"$schema"} for rel in rels)


def _file_used(root: Path, tool: str, recorded: dict[str, list[dict]]) -> str:
    """The file asink changes for a tool: if it reads several, the one that has asink's servers, or the first that's there."""
    rels = (SERVER_FILES[tool], *OTHER_FILES.get(tool, ()))
    if len(rels) == 1:
        return rels[0]
    for rel in rels:
        _check_way(root, rel)
    there = [rel for rel in rels if (root / rel).exists()]
    ours = [rel for rel in there if not recorded.keys().isdisjoint(_servers_in(_read_file(root, rel), tool, rel))] if recorded else []
    return [*ours, *there, rels[0]][0]


def _elsewhere(root: Path, tool: str, used: str) -> dict[str, list[tuple[str, object]]]:
    """The servers a tool reads from places other than the one asink changes, by name, each with its file: another file, or version 2's own list."""
    found: dict[str, list[tuple[str, object]]] = {}
    for rel in (SERVER_FILES[tool], *OTHER_FILES[tool], *READ_TOO[tool]) if tool in OTHER_FILES else ():
        place = rel if rel.startswith(".") else f"~/{rel}"  # since only what starts with a dot is shown from ~/ by itself
        servers = _servers_in(_read_file(root, rel), tool, place)
        newer = servers.get("servers")
        for there in (newer if isinstance(newer, dict) else {}, servers if (root / rel).resolve() != (root / used).resolve() else {}):
            for name, server in there.items():
                found.setdefault(name, []).append((place, server))
    return found


def _taken_for_one(tool: str, wanted: dict[str, dict], yours: list[str]) -> list[str]:
    """A problem for each of asink's servers that a tool would take for the same one as another, asink's or yours, by NAMED_AS."""
    problems, first = [], {}
    for name in dict.fromkeys([*wanted, *yours] if tool in NAMED_AS else []):
        other = first.setdefault(NAMED_AS[tool](name), name)
        if other != name and other in wanted:
            problems.append(f"{TOOLS[tool][0]} takes the MCP servers {other} and {name} for one, and would use only one of them. Rename one, or leave {TOOLS[tool][0]} out of one's tools.")
    return problems


def _plan(root: Path, servers: list[Server], tools: list[str], record: dict[str, dict[str, list[dict]]]) -> tuple[dict[str, FilePlan], list[str]]:
    """What to change in every tool's file, and everything in the way. Nothing is changed if there's a problem."""
    wanted, plans, problems, places = _wanted(servers, tools), {}, [], {}
    check_servers(servers, tools)
    for tool, rel in SERVER_FILES.items():
        if not wanted.get(rel) and not record.get(rel):
            continue
        try:
            used = _file_used(root, tool, record.get(rel, {}))
            other = places.setdefault(_inside(root, used), used)
            if other != used:
                raise ValueError(f"{other} and {used} lead to the same file, but each needs MCP servers of its own. Remove the link, then run {_command(root, 'sync')}.")
            plans[tool] = _plan_file(root, tool, wanted.get(rel, {}), record.get(rel, {}))
            problems += plans[tool].problems
        except (OSError, ValueError) as error:
            problems.append(_message(error))
    if "claude-code" in plans and plans["claude-code"].entries:
        try:
            _find_claude(root)
        except ValueError as error:
            problems.append(str(error))
    return plans, problems


def _read_file(root: Path, rel: str) -> str:
    """A tool's settings, or nothing if there's no file."""
    _check_way(root, rel)
    path = root / rel
    return _read_settings(path, rel) if path.exists() else ""


def _key(tool: str) -> str:
    """What holds the servers in a tool's settings."""
    return "mcp_servers" if tool == "codex" else "mcp" if tool in OTHER_FILES else "mcpServers"


def _servers_in(raw: str, tool: str, rel: str) -> dict:
    key = _key(tool)
    servers = (_toml(raw, rel) if tool == "codex" else _json(raw, rel)).get(key, {})
    if not isinstance(servers, dict):
        raise ValueError(f"{rel}: {key} must hold a {'table' if tool == 'codex' else 'JSON object'} of servers")
    return servers


def _json(raw: str, rel: str) -> dict:
    return _settings(raw if raw.strip() else "{}", rel)  # an empty file, as Antigravity leaves one, has no settings yet


def _json_text(raw: str, entries: dict[str, dict | None], tool: str, rel: str, asks: bool) -> str | None:
    settings = _json(raw, rel)
    servers = settings.setdefault(_key(tool), {})
    for name, entry in entries.items():
        if entry is None:
            del servers[name]
        else:
            servers[name] = entry
    if not servers and tool not in FIRST_TOOLS:
        del settings[_key(tool)]  # which it may not have had before asink's
    if asks:
        settings["permission"] = {"bash": "ask"}
    return _settings_text(settings, raw, rel, tool == "goose" and not settings)


# Changing Codex's config.toml as text, since Python reads TOML but can't write it.


def _toml(raw: str, rel: str) -> dict:
    try:
        # A BOM, as Notepad can leave, isn't TOML's. Numbers as text, so that nan, which never equals itself, does.
        return load_toml(raw.removeprefix("\ufeff"), parse_float=str)
    except ValueError as error:
        raise ValueError(f"{rel} isn't valid TOML: {error}") from None


def _codex_text(raw: str, entries: dict[str, dict | None], rel: str) -> str:
    """config.toml with the servers written or removed, and every other line as it was. It's read back, and is an error
    unless it says what it did before, with only those changes."""
    wanted, text = copy.deepcopy(_toml(raw, rel)), raw
    servers = wanted.setdefault("mcp_servers", {})
    for name, entry in entries.items():
        text = _codex_server(text, name, entry, name in servers)
        if entry is None:
            del servers[name]
        else:
            servers[name] = entry
    try:
        same = _without_empty(_toml(text, rel)) == _without_empty(wanted)
    except ValueError:
        same = False
    if not same:
        raise ValueError(
            f"asink can't change the MCP servers in {rel} as they're written, such as mcp_servers = {{ ... }} on one line, so it left the file alone. "
            f"Give each server an [mcp_servers.<name>] table of its own, then run {_command(Path.home(), 'sync')}."
        )
    return text


def _without_empty(settings: dict) -> dict:
    """settings, the same with no servers as with an empty table of them."""
    return {key: value for key, value in settings.items() if key != "mcp_servers" or value}


def _codex_server(raw: str, name: str, entry: dict | None, there: bool) -> str:
    """raw with one server's table added at the end, updated where it is, or removed, its sub-tables too. An update changes only
    asink's fields. Comments stay, except one at the end of a line asink wrote."""
    newline = "\r\n" if "\r\n" in raw else "\n"
    lines = [f"{key} = {_toml_value(value)}{newline}" for key, value in (entry or {}).items() if key in CODEX_FIELDS]
    if not there:
        gap = "" if not raw.strip("\ufeff") else newline if raw.endswith("\n") else newline * 2
        return f"{raw}{gap}[mcp_servers.{name}]{newline}{''.join(lines)}"
    kept: list[str] = []
    path: list[str] = []  # the table the line is in
    for chunk, parsed in _statements(raw):
        header = chunk.lstrip("\ufeff \t").startswith("[")
        if header:
            path = _table(parsed)
        if path[:2] != ["mcp_servers", name] or not parsed:  # nothing parsed: a comment, or a blank line
            kept.append(chunk)
        elif entry is None:
            if header and len(path) == 2 and kept and not kept[-1].strip():
                kept.pop()  # the blank line asink put before it
        elif header and len(path) == 2:
            kept += [chunk, *lines]
        elif (key := (path[2:] or [*parsed])[0]) in entry and key not in CODEX_FIELDS:  # yours or Codex's, and it stays
            kept.append(chunk)
    return "".join(kept)


def _statements(raw: str) -> list[tuple[str, dict]]:
    """TOML's text in pieces, each a header, a key with its whole value, or a comment or blank line, with what each says on
    its own. A value over several lines ends at the first line where it's valid, so a [header] inside one isn't taken for a header."""
    found, chunk = [], ""
    for line in re.findall(r"[^\n]*\n|[^\n]+", raw):
        start, chunk = not chunk, chunk + line
        if start or re.search(r"""[\]}]|\"""|'''""", line):  # what a value over several lines can end with
            try:
                found.append((chunk, load_toml(chunk.removeprefix("\ufeff"))))
                chunk = ""
            except ValueError:
                pass
    return [*found, (chunk, {})] if chunk else found


def _table(parsed: dict) -> list[str]:
    """The names in a header, such as mcp_servers and github, from what it says on its own."""
    path = []
    while parsed:
        [(name, parsed)] = parsed.items()
        path.append(name)
        parsed = parsed[0] if isinstance(parsed, list) else parsed  # [[name]]
    return path


def _toml_value(value: str | list | dict) -> str:
    """A value in TOML. A JSON string of printable text is one of TOML's too."""
    if isinstance(value, dict):
        return f"{{ {', '.join(f'{json.dumps(key)} = {_toml_value(item)}' for key, item in value.items())} }}"
    return json.dumps(value, ensure_ascii=False)


# Claude Code's own commands change its file, which also holds your sign-in, and which it rewrites as it runs.


def _find_claude(root: Path, windows: bool = os.name == "nt") -> str:
    """The claude program's full path, or an error that says how to go on without one."""
    if program := _find_program("claude", windows):
        return program
    # cmd.exe, which would run a claude.cmd, reads the quotes and symbols in a server's JSON as its own.
    why = " asink can't use claude.cmd, since cmd.exe would misread what it's given." if windows else ""
    raise ValueError(
        f"asink changes Claude Code's MCP servers with its own command, and there's no {'claude.exe' if windows else 'claude'} in the folders on your PATH.{why} "
        f"Install Claude Code, or add its folder to your PATH, then run {_command(root, 'sync')}."
    )


def _run_claude(root: Path, action: str, name: str, *rest: str) -> None:
    """Run claude mcp for your user settings. What it prints isn't repeated, since it could hold your settings."""
    command = [_find_claude(root), "mcp", action, "--scope", "user", name, *rest]
    # Without CLAUDE_CONFIG_DIR, which would have it change another file than the one asink reads.
    env = {key: value for key, value in os.environ.items() if key != "CLAUDE_CONFIG_DIR"}
    again = f"Run {_command(root, 'sync')} again to finish."
    try:
        code = subprocess.run(command, cwd=root, env=env, stdin=subprocess.DEVNULL, capture_output=True, timeout=CLAUDE_TIMEOUT).returncode
    except subprocess.TimeoutExpired:
        raise ValueError(f"claude mcp {action} didn't finish in {CLAUDE_TIMEOUT} seconds, for the MCP server {name}. {again}") from None
    if code:
        raise ValueError(f"claude mcp {action} failed with exit code {code}, for the MCP server {name}. {again}")


def _change_claude(root: Path, name: str, entry: dict | None, plan: FilePlan, lines: list[str]) -> None:
    """Change one server, and add to lines what you may have to do after. Removing one also removes your sign-in to it, so an
    update, which is a removal and an addition, is only ever made when the server's definition changed."""
    if name not in plan.added:
        _run_claude(root, "remove", name)
        if name in plan.remote:
            again = "If you add it back, you may need to sign in again." if entry is None else "You may need to sign in again, with /mcp."
            lines.append(f"note: Claude Code drops its sign-in to {name} with the old entry. {again}")
    lines += _taken_note(root, "claude-code", name, plan)  # gone, whether or not the server can be added back
    if entry is not None:
        try:
            _run_claude(root, "add-json", name, json.dumps(entry))
        except (OSError, ValueError) as error:
            if name in plan.added or name in _servers_in(_read_file(root, SERVER_FILES["claude-code"]), "claude-code", SERVER_FILES["claude-code"]):
                raise
            again = f"Run {_command(root, 'sync')} again"
            why = _message(error).removesuffix(f" {again} to finish.").removesuffix(".")
            raise ValueError(f"{why}. Claude Code no longer has it. {again} to put it back.") from None
    there = _servers_in(_read_file(root, SERVER_FILES["claude-code"]), "claude-code", SERVER_FILES["claude-code"]).get(name)
    done = there is None if entry is None else _same("claude-code", there, entry)
    if not done:
        raise ValueError(
            f"claude mcp didn't leave the MCP server {name} in {SERVER_FILES['claude-code']} as asink asked. Run {_command(root, 'check')} to see how it is."
        )


# Syncing.


def _read_record(root: Path) -> dict[str, dict[str, list[dict]]]:
    """What asink wrote, as each file's servers, and each one's entries. Without it, every server is yours."""
    _check_way(root, RECORD)
    path = root / RECORD
    if not path.exists():
        return {}
    advice = "Restore it, or delete it. Without it, asink takes every MCP server in your tools' settings for yours, so it won't change or remove any."
    try:
        record = _settings(_read_settings(path, RECORD), RECORD).get("servers")
    except ValueError as error:
        raise ValueError(f"{str(error).removesuffix('.')}. {advice}") from None
    # Only files and names asink writes, since each name is printed, and passed to claude, where --help would be an option.
    if not isinstance(record, dict) or not all(
        rel in SERVER_FILES.values() and isinstance(servers, dict) and all(
            _is_name(name) and isinstance(entries, list) and all(isinstance(entry, dict) for entry in entries) for name, entries in servers.items()
        )
        for rel, servers in record.items()
    ):
        raise ValueError(f"{RECORD} isn't as asink writes it. {advice}")
    return record


def _write_record(root: Path, before: dict, record: dict) -> dict:
    """Save the record if it changed, or remove it if it's empty. Returns what it now holds."""
    record = {rel: servers for rel, servers in record.items() if servers}
    if record != before:
        _apply(root, {RECORD: _settings_text({"servers": record}, "", RECORD) if record else None}, {RECORD: 0o600})
    elif record:
        tighten(root, RECORD)
    return record


def sync_servers(root: Path, chosen: bool = False) -> tuple[list[str], list[str]]:
    """What sync --global and init --global do last, run by hand, never from a hook: add, update and remove your MCP servers in
    each tool's settings. What it changed, ready to print, and what's wrong. A problem found first stops it before it changes
    anything. One while it changes a tool's file doesn't stop the others. chosen is for init, where you've just chosen the tools."""
    try:
        servers, record = load_servers(root), _read_record(root)
        if not servers and not record:
            return [], []
        tools = load_config(root)
        plans, problems = _plan(root, servers, tools, record)
        if problems:
            return [], problems
        wanted = _wanted(servers, tools)
        # The old and the new first, so if asink stops halfway, the next sync knows both for its own.
        during = {**record}
        for tool, plan in plans.items():
            rel = SERVER_FILES[tool]
            old = record.get(rel, {})
            new = {name: [entry] for name, entry in plan.entries.items() if entry} if tool == "claude-code" else plan.record  # whole, to add back
            during[rel] = {name: old.get(name, []) + [entry for entry in new.get(name, []) if entry not in old.get(name, [])] for name in {**old, **new}}
        if any(plan.entries for plan in plans.values()):
            record = _write_record(root, record, during)
    except (OSError, ValueError) as error:
        return [], [_message(error)]
    changed = {name for plan in plans.values() for name, entry in plan.entries.items() if entry}
    lines, notes, done = [], _missing_notes([server for server in servers if chosen or server.name in changed or not _tools_of(server, tools)], tools), {**during}
    for tool, planned in plans.items():
        rel = SERVER_FILES[tool]
        try:
            if planned.entries:
                # Read again, just before the change, since the tool may have written the file meanwhile.
                first, planned = planned, _plan_file(root, tool, wanted.get(rel, {}), record.get(rel, {}))
                planned.taken |= {name: names for name, names in first.taken.items() if names}  # the record no longer has them
                if planned.problems:
                    raise ValueError(" ".join(planned.problems))
                if planned.entries and tool != "claude-code":  # none, if the tool has just made the change itself
                    _apply(root, {planned.rel: planned.text})
                failed = len(problems)
                for name, entry in planned.entries.items():
                    if tool == "claude-code":
                        try:
                            _change_claude(root, name, entry, planned, notes)
                        except (OSError, ValueError) as error:  # which doesn't stop the other servers
                            problems.append(_message(error))
                            continue
                        notes.append("note: a Claude Code session that's open keeps its old MCP servers until you restart it.")
                    else:
                        notes += _taken_note(root, tool, name, planned)
                    lines.append(_said(root, planned.rel, name, entry, name in planned.added))
                notes += _env_notes([server for server in servers if planned.entries.get(server.name)], [tool])
                if planned.asks:
                    notes.append("note: asink also set Kilo Code to ask before each command, as it does for a new user. With a server in its settings, it would have allowed them all.")
                if len(problems) > failed:
                    continue  # the record keeps the old and the new, for the next sync
            done[rel] = planned.record
        except (OSError, ValueError) as error:
            problems.append(_message(error))
    try:
        _write_record(root, record, done)
    except (OSError, ValueError) as error:
        problems.append(_message(error))
    return [*lines, *dict.fromkeys(notes)], problems


def _taken_note(root: Path, tool: str, name: str, plan: FilePlan) -> list[str]:
    said = _taken_out(name, plan)
    return [f"note: {name} in {shown(plan.rel, root)} is a {said}. Add back any it still needs."] if said else []


def _taken_out(name: str, plan: FilePlan) -> str:
    """What asink takes out of a server, if anything, by name, since a value could be a secret."""
    entry, taken = plan.entries[name], plan.taken.get(name)
    return f"{'local' if entry.get('command') else 'remote'} server now, so asink takes out {', '.join(map(_safe, taken))}" if entry and taken else ""


def _env_notes(servers: list[Server], tools: list[str]) -> list[str]:
    """For each server with env that goes to a tool whose settings don't name them: what it needs there."""
    return [
        f"note: {TOOLS[tool][0]} passes on only the variables it was started with, so {server.name} works there only if {', '.join(server.env)} "
        f"{'is' if len(server.env) == 1 else 'are'} set where you start it."
        for server in servers if server.env for tool in _tools_of(server, tools) if tool in PASSES_ALL
    ]


def _missing_notes(servers: list[Server], tools: list[str]) -> list[str]:
    """For each tool in config.toml that asink can't add servers to yet, or not this kind: those that would go there."""
    notes = []
    for tool in dict.fromkeys(tools):
        if names := [server.name for server in servers if (not server.tools or tool in server.tools) and not _takes(tool, server)]:
            be, them = ("isn't", "it") if len(names) == 1 else ("aren't", "them")
            why = f"asink can add only MCP servers with command to {TOOLS[tool][0]}" if tool in SERVER_FILES else not_yet([tool], "add MCP servers to")
            notes.append(f"note: {why}, so {_and(names)} {be} there. If you want {them} there, add {them} in {TOOLS[tool][0]}'s own settings.")
    return notes


def _said(root: Path, rel: str, name: str, entry: dict | None, added: bool) -> str:
    """A line for a change, with what the server runs, as a JSON list, or its address. Only the file's path goes through shown(),
    which would write ~/ before an argument such as .config too. The rest was checked to be printable as it was read."""
    file = shown(rel, root)
    if entry is None:
        return f"removed MCP server {name} from {file}"
    command = entry.get("command")
    runs = json.dumps(command if isinstance(command, list) else [command, *entry.get("args", [])], ensure_ascii=False) if command else next(entry[key] for key in ("url", *ADDRESS.values()) if key in entry)
    return f"{'added' if added else 'updated'} MCP server {name} {'to' if added else 'in'} {file}: {runs}"


def report_servers(root: Path) -> tuple[list[str], bool]:
    """What check --global says about your MCP servers, and whether all is well."""
    try:
        servers, record, tools = load_servers(root), _read_record(root), load_config(root)
        if not servers and not record:
            return [], True
        plans, problems = _plan(root, servers, tools, record)
    except (OSError, ValueError) as error:
        return [f"error  {_message(error)}"], False
    lines = [f"error  {problem}" for problem in problems]
    changes = [
        f"error  {'should be removed' if entry is None else 'missing' if name in plan.added else 'out of date'}: MCP server {name} in {plan.rel}"
        + (f". It's a {said}, which it can't start with or shouldn't keep." if (said := _taken_out(name, plan)) else "")
        for tool, plan in plans.items() for name, entry in plan.entries.items()
    ]
    if changes:
        lines += [*changes, f"       Run {_command(root, 'sync')} to update them."]
    if not lines:
        lines.append("ok     The MCP servers in each tool's settings are up to date.")
    ok = not problems and not changes
    lines += [note.replace("note:", "note  ", 1) for note in [*_env_notes(servers, tools), *_missing_notes(servers, tools)]]
    for server in servers:
        if "grok-build" in tools and "claude-code" in (goes := _tools_of(server, tools)) and "grok-build" not in goes:
            lines.append(f"note   Grok Build's Terminal UI reads Claude Code's MCP servers too, so {server.name} reaches it, though its tools leave Grok Build out.")
    return lines, ok


def server_notice(root: Path) -> str | None:
    """A line for you, from a global hook as a session starts, when your MCP servers aren't in the tools' settings as
    ~/.asink/agents.toml has them. A hook never changes them, since in a session, asink may be a project's own."""
    try:
        servers, record = load_servers(root), _read_record(root)
        if not servers and not record:
            return None
        plans, problems = _plan(root, servers, load_config(root), record)
    except (OSError, ValueError):
        problems = [""]
    if problems:
        return "asink: asink can't update your MCP servers. Run asink check --global in a terminal to see why."
    if any(plan.entries for plan in plans.values()):
        return "asink: your MCP servers are out of date. Run asink sync --global in a terminal to update them."
    return None
