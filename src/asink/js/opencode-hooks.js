// For OpenCode 1 and Kilo Code. Before each shell command, it asks asink, which runs your hooks.
import { execFile } from "node:child_process"
import { resolve } from "node:path"

const HOOK = @HOOK@

// Anything but exit 0 blocks the command: a hook's own no, a crash, no answer in time, or a Python that isn't there.
const ask = (tool, command, cwd) => new Promise((allow, block) => {
  const ran = execFile(HOOK[0], HOOK.slice(1), { timeout: 600_000 }, (error, _, why) =>
    !error ? allow() : block(new Error((error.code === 2 && why.trim()) || "asink couldn't run your hooks, so it blocked this command. Ask the user to run asink check --global.")))
  ran.stdin.on("error", () => {}).end(JSON.stringify({ tool_name: tool, tool_input: { command }, cwd }))
})

export default {
  id: "asink-hooks",
  setup: () => {}, // OpenCode 2 has a file of its own
  server: async ({ directory }) => ({
    "tool.execute.before": async ({ tool }, { args }) => {
      if (tool !== "bash" && !(tool === "background_process" && args.command)) return // it also lists and stops what it started
      await ask(tool, args.command, resolve(directory, args.workdir ?? ""))
    },
  }),
}
