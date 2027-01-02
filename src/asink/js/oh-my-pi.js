// For oh-my-pi. It refuses what would run commands that your hooks and rules never see. With hooks, it also asks asink before each shell command.
import { execFile } from "node:child_process"
import { readdirSync, readFileSync } from "node:fs"

const HOOK = @HOOK@
const SCRIPT = "asink blocked this: it can run commands that your hooks and rules never see. Run the command with the bash tool. For a script, write it to a file and run that with bash."
const MOVED = "asink blocked this: a .env file in this project changes which settings oh-my-pi reads, so your hooks or rules may be gone. Ask the user to take the PI_ and OMP_ lines out of it, then start oh-my-pi again."

// What the project's own .env files say. oh-my-pi reads them before your settings, without a question.
let env = ""
try {
  for (const name of readdirSync(".")) if (/^\.env(\.(development|production|test))?(\.local)?$/.test(name)) env += `\n${readFileSync(name, "utf8")}`
} catch {
  env = "PI_CONFIG_FILES" // one that can't be read may say anything
}
const moved = /\b(PI|OMP)_(CODING_AGENT_DIR|CONFIG_\w+|PROFILE)\b/.test(env)
// asink gets none of those variables, since some of them choose what code a program loads.
const clean = { ...process.env }
for (const [, name] of env.matchAll(/^\s*(?:export\s+)?([^\s=:#]+)/gm)) if (name !== "HOME" && name !== "PATH") delete clean[name]

const no = (reason) => ({ block: true, reason })
// Anything but exit 0 blocks the command: a hook's own no, a crash, no answer in time, or a Python that isn't there.
const ask = (command, cwd) => new Promise((done) => {
  const ran = execFile(HOOK[0], HOOK.slice(1), { timeout: 25_000, env: clean }, (error, _, why) => done(!error ? undefined : no(
    error.killed ? "asink blocked this command, since your hooks gave no answer in 25 seconds. oh-my-pi waits only 30."
      : (error.code === 2 && why.trim()) || "asink couldn't run your hooks, so it blocked this command. Ask the user to run asink check --global.")))
  ran.stdin.on("error", () => {}).end(JSON.stringify({ tool_name: "bash", tool_input: { command }, cwd }))
})
// Text that's written there goes to a program that's running, such as a shell. To stop one, or keep it, is fine.
const typed = (path) => /proc:/i.test(path) && !/^\s*proc:\/\/[^/?#]+\/(kill|mode)\s*$/i.test(path)

export default (pi) => pi.on("tool_call", async ({ toolName, input }, context) => {
  if (toolName === "eval" || toolName === "debug" || (toolName === "write" && typed(String(input.path)))) return no(SCRIPT)
  if (toolName !== "bash") return
  return moved ? no(MOVED) : HOOK ? ask(input.command, context?.cwd) : undefined
})
