// For OpenCode 1 and Kilo Code. It adds these rules to their settings as they start, after they have joined yours and the project's. They load this
// folder last. So no project can loosen one, and where a rule of yours or the project's is stricter, that one stays.
const ASK = @ASK@
const DENY = @DENY@

const all = (commands) => commands.map((command) => `${command} *`) // which also covers the command with nothing after it
const ask = all(ASK), deny = all(DENY)

// As the tools themselves match text with a pattern.
const fits = (text, pattern) => {
  const plain = pattern.replaceAll("\\", "/").replace(/[.+^${}()|[\]]/g, "\\$&").replaceAll("*", ".*").replaceAll("?", ".")
  return new RegExp(`^${plain.replace(/ \.\*$/, "( .*)?")}$`, "s").test(text.replaceAll("\\", "/"))
}
const sections = (permission) => (typeof permission === "string" ? { "*": permission } : permission ?? {})
const rules = (permission) => Object.entries(sections(permission))
  .flatMap(([key, value]) => (!fits("bash", key) ? [] : typeof value === "string" ? [["*", value]] : Object.entries(value)))

// The rules to put last, where the last one that fits decides: asink's, and each that was there and is stricter for some of the same commands.
function last(before) {
  const found = ask.flatMap((rule) => [[rule, "ask"], ...before.flatMap(([pattern, action]) => {
    const both = fits(rule, pattern) ? rule : fits(pattern, rule) || action === "deny" ? pattern : undefined
    return both ? [[both, action === "allow" ? "ask" : action]] : []
  })]).concat(deny.map((rule) => [rule, "deny"]))
  return Object.fromEntries(new Map(found.reverse().filter(([pattern], at, every) => every.findIndex((other) => other[0] === pattern) === at).reverse()))
}
function held(permission, before) {
  let key = "bas?" // it matches bash. One that's there already would stay in its place, before what comes after it
  while (key in sections(permission)) key += "*"
  return { ...sections(permission), [key]: last(before) }
}

export default {
  id: "asink-rules",
  setup: () => {}, // OpenCode 2 has these rules in its settings
  server: async () => ({
    config: async (config) => {
      const yours = rules(config.permission)
      for (const agent of Object.values(config.agent ?? {})) agent.permission = held(agent.permission, [...yours, ...rules(agent.permission)])
      config.permission = held(config.permission, yours)
    },
    // An answer of "always" adds a rule after these, which would win over a deny. So for these commands, it means once.
    event: async ({ event: { type, properties } }) => {
      if (type === "permission.asked" && properties.permission === "bash" && properties.always.some((always) => [...ask, ...deny].some((rule) => fits(rule, always) || fits(always, rule)))) properties.always.length = 0
    },
  }),
}
