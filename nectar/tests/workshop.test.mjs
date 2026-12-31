// Run from Spark with node --test nectar/tests/workshop.test.mjs.
// Exercise the real renderers in a small text-only DOM. No provider or server.
import {test} from "node:test";
import assert from "node:assert/strict";
import {readFile} from "node:fs/promises";
import {createHash} from "node:crypto";

class Element extends EventTarget {
  constructor(tag) {
    super();
    this.tag = tag;
    this.children = [];
    this.textContent = "";
    this.classList = {add() {}};
  }
  append(...children) {
    for (const child of children) child.parent = this;
    this.children.push(...children);
  }
  replaceChildren(...children) { this.children = []; this.append(...children); }
  remove() { this.parent.children = this.parent.children.filter(c => c !== this); }
  setAttribute(name, value) { this[name] = value; }
  setCustomValidity(message) { this.message = message; }
  focus() {}
  fire(type) { this.dispatchEvent(new Event(type, {cancelable:true})); }
  get all() { return [this, ...this.children.flatMap(c => c.all)]; }
  get copy() { return this.all.map(c => c.textContent).join(" "); }
  field(name) { return this.all.find(c => c.name === name); }
  byLabel(text) { return this.all.find(c => c.textContent === text); }
  get forms() { return this.all.filter(c => c.tag === "form" && !c.hidden); }
  set innerHTML(_) { throw Error("Use text nodes"); }
}

globalThis.document = Object.assign(new Element("document"), {
  documentElement:{dataset:{theme:"dark"}}, createElement:tag => new Element(tag)
});
globalThis.Option = class extends Element {
  constructor(text, value) { super("option"); this.textContent = text; this.value = String(value); }
};
// Deliberately skip browser validity checks so tests cover explicit consent guards too.
globalThis.FormData = class {
  constructor(form) {
    return form.all.filter(c => c.name && (c.type !== "checkbox" || c.checked)).map(c => [c.name, c.value]);
  }
};

const asset = new URL("../../hive/hiveapp/assets/workshop.js", import.meta.url);
const source = await readFile(asset, "utf8") +
  "\nexport {example, workbench, result, askAI, requestFields, nextStep};";
const {example, workbench, result, askAI, requestFields, nextStep} =
  await import("data:text/javascript;base64," + Buffer.from(source).toString("base64"));

test("the standalone demo accepts a real idea, starts over and needs no server", async () => {
  const html = await readFile(new URL("../../examples/first-idea.html", import.meta.url), "utf8");
  const script = html.split("<script>")[1].split("</script>")[0];
  assert.ok(html.includes("default-src 'none'"));
  assert.ok(html.includes("script-src 'sha256-" + createHash("sha256").update(script).digest("base64") + "'"));
  assert.doesNotMatch(script, /\b(?:fetch|import)\s*\(|innerHTML|Storage/);
  const items = Object.fromEntries([...html.matchAll(/<(\w+) id="(\w+)"/g)]
    .map(([, tag, id]) => [id, new Element(tag)]));
  const form = new Element("form");
  items.idea.textContent = "What do you want to make?";
  Function("document", script)({...document, getElementById:id => items[id], querySelector:() => form});
  const submit = value => { items.entry.value = value; form.onsubmit({preventDefault() {}}); };
  submit("   ");
  assert.equal(items.idea.textContent, "What do you want to make?");
  submit("My own idea");
  submit("<b>Try it</b>");
  assert.equal(items.idea.textContent, "My own idea");
  assert.equal(items.tasks.children.length, 1);
  assert.ok(items.tasks.byLabel("<b>Try it</b>"));
  assert.ok(items.tasks.all.some(c => c.type === "checkbox"));
  items.reset.onclick();
  assert.equal(items.tasks.children.length, 0);
  assert.equal(items.sample.hidden, false);
  items.sample.onclick();
  assert.match(items.idea.textContent, /dark mode/);
  assert.equal(items.tasks.children.length, 2);
});

const data = {version:8, session:{id:5, revision:3}};
const steps = [
  {role:"first", label:"First worker", status:"ready", actions:["answer"]},
  {role:"second", label:"Second worker", status:"ready", actions:["answer"]},
  {role:"challenge", label:"Challenge", status:"locked", actions:[]},
  {role:"handoff", label:"Handoff", status:"locked", actions:[]}
];

test("a worked example offers no send or submission and closes at its own revision", () => {
  const panel = new Element("div");
  let closed = false;
  const session = {question:"Why is this page bright again?", excerpt:"<b>Dark mode</b>",
    first:"Follow the computer", second:"Remember my choice",
    steps:steps.map(s => ({...s, answer:s.label}))};
  example(panel, session, () => { closed = true; });
  assert.equal(panel.forms.length, 0);
  assert.ok(panel.byLabel(session.excerpt));
  assert.ok(panel.byLabel(session.first) && panel.byLabel(session.second));
  assert.ok(panel.byLabel("How would you check?") && panel.byLabel("What would you change?"));
  assert.deepEqual(panel.all.filter(n => n.tag === "button").map(n => n.textContent), ["Close example"]);
  panel.byLabel("Close example").fire("click");
  assert.ok(closed);
  const fields = action => Object.fromEntries(requestFields(data, action, {}));
  assert.deepEqual(fields("example"), {action:"example", version:"8"});
  assert.deepEqual(fields("cancel"), {action:"cancel", version:"8", session:"5", revision:"3"});
});

test("workers stay independent, lock later roles and allow a note after a failed request", () => {
  const panel = new Element("div");
  const session = {...data.session, question:"Check both", first:"Estimate", second:"Try it", steps};
  const calls = [];
  const render = role => {
    panel.replaceChildren();
    workbench(panel, {session, actions:["cancel"]}, role, () => ({}), (...args) => calls.push(args));
  };
  render("second");
  assert.equal(panel.byLabel("Second worker")["aria-pressed"], "true");
  assert.equal(panel.byLabel("Challenge").disabled, true);
  assert.equal(panel.byLabel("Handoff").disabled, true);
  assert.equal(panel.byLabel("Estimate"), undefined);
  assert.ok(panel.byLabel("Try it"));
  const waiting = {...steps[0], status:"waiting", actions:[], run:{status:"requested", id:4}};
  session.steps = [waiting, ...steps.slice(1)];
  assert.equal(nextStep(session.steps).role, "second");
  render("first");
  assert.equal(panel.field("answer"), undefined);
  assert.ok(panel.byLabel("Open request in Agents"));
  waiting.status = "decision";
  assert.equal(nextStep(session.steps).role, "first");
  session.steps[0] = {...steps[0], run:{id:4, name:"Scout", sponsor:"owner", status:"failed"}};
  render("first");
  assert.match(panel.copy, /won’t retry/);
  assert.equal(panel.byLabel("Preview AI brief"), undefined);
  panel.field("answer").value = "Checked by hand";
  panel.forms[0].fire("submit");
  assert.deepEqual(calls, [["answer", {role:"first", answer:"Checked by hand"}]]);
});

test("only the chosen sponsor and authorized role are sent and changing route resets consent", () => {
  const calls = [];
  const step = {role:"challenge", prompt:"<img src=x>", context:"only kept notes", packet:"verbatim\npacket", preview:"opaque"};
  const agents = [
    {id:2, name:"Scout", sponsor:"maker", provider:"manual", label:"By hand"},
    {id:3, name:"Reader", sponsor:"friend", provider:"remote", label:"Remote · test"}
  ];
  const panel = askAI(step, agents, (action, fields) => calls.push(Object.fromEntries(requestFields(data, action, fields))));
  for (const key of ["prompt", "context", "packet"]) assert.ok(panel.byLabel(step[key]));
  const select = id => { panel.field("agent").value = id; panel.field("agent").fire("change"); };
  select("2");
  assert.equal(panel.field("remote"), undefined);
  panel.field("consent").checked = true;
  select("3");
  assert.ok(!panel.field("consent").checked);
  assert.ok(panel.field("remote").required && panel.field("consent").required);
  panel.field("consent").checked = true;
  panel.forms[0].fire("submit");
  assert.equal(calls.length, 0);
  panel.field("remote").checked = true;
  panel.forms[0].fire("submit");
  assert.deepEqual(calls, [{action:"request", version:"8", session:"5", revision:"3",
    role:"challenge", preview:"opaque", agent:"3", consent:"yes", remote:"yes"}]);
});

test("preview, edit and reconfirm share only the assignee’s final text", () => {
  const panel = new Element("div");
  const calls = [];
  const draft = {kind:"observation", summary:"My summary", evidence:"<script>evidence</script>", first:"private"};
  result(panel, draft, (...args) => calls.push(args));
  panel.forms[0].fire("submit");
  assert.ok(panel.byLabel(draft.evidence));
  assert.ok(panel.field("confirm").required);
  panel.field("confirm").checked = true;
  panel.byLabel("Edit draft").fire("click");
  panel.field("summary").value = " Edited ";
  panel.forms[0].fire("submit");
  assert.ok(!panel.field("confirm").checked);
  panel.forms[0].fire("submit");
  assert.equal(calls.length, 0);
  panel.field("confirm").checked = true;
  panel.forms[0].fire("submit");
  assert.deepEqual(calls, [["submit", {kind:"observation", summary:"Edited", evidence:draft.evidence, confirm:"yes"}]]);
});
