// Headless-Chromium driver for ROIzor Studio (a tiny stand-in for chromium-cli).
// Reads one command per line from stdin, runs it against one page, prints a line per command.
//
//   node .claude/skills/run-roizor-studio/driver.mjs [--headed] [--base http://localhost:5173] < script.txt
//
// Commands (selectors are Playwright selectors: css, text=..., role=button[name="..."], button:has-text("..."))
//   nav <path-or-url>          go to a page (path is joined to --base)
//   login [email]              sign in through the real form (default smoke@example.com), wait for the Studio
//   wait-for <selector>        wait until visible (15s)
//   click <selector>           click
//   dblclick <selector>        double-click
//   fill <selector> | <text>   type into a field (goes through React's onChange); note the " | " separator
//   press <key>                keyboard press on the page, e.g. Enter, Shift+1, Delete
//   screenshot [name]          full-viewport PNG to shots/<name>.png (default shot-N)
//   text [selector]            print innerText (default body), first 1500 chars
//   count <selector>           print how many elements match
//   eval <js expression>       print the result of evaluating in the page
//   url                        print the current URL
//   sleep <ms>                 wait a fixed time (prefer wait-for)
//   errors                     print console errors and page errors collected so far
//   # ...                      comment
// Exits 1 if any command failed or the page threw an uncaught error.
import { createInterface } from "node:readline";
import { mkdirSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { chromium } from "playwright";

const args = process.argv.slice(2);
const base = (args.includes("--base") ? args[args.indexOf("--base") + 1] : "http://localhost:5173").replace(/\/$/, "");
const headed = args.includes("--headed");
const shots = resolve(join(dirname(fileURLToPath(import.meta.url)), "shots"));
mkdirSync(shots, { recursive: true });

const browser = await chromium.launch({ headless: !headed });
const context = await browser.newContext({ viewport: { width: 1440, height: 900 } });
const page = await context.newPage();
page.setDefaultTimeout(15000);

const errors = [];
page.on("console", (m) => m.type() === "error" && errors.push(`console: ${m.text()}`));
page.on("pageerror", (e) => errors.push(`pageerror: ${e.message}`));

let n = 0;
let failed = 0;
const out = (s) => process.stdout.write(s + "\n");

async function run(line) {
  const sp = line.indexOf(" ");
  const cmd = sp < 0 ? line : line.slice(0, sp);
  const rest = sp < 0 ? "" : line.slice(sp + 1).trim();
  switch (cmd) {
    case "nav":
      await page.goto(rest.startsWith("http") ? rest : base + (rest || "/"), { waitUntil: "domcontentloaded" });
      return page.url();
    case "login": {
      await page.goto(base + "/login", { waitUntil: "domcontentloaded" });
      await page.getByLabel("Work email").fill(rest || "smoke@example.com");
      await page.getByRole("button", { name: "Continue with email" }).click();
      // Sign-in goes to "/", which redirects a browser with no draft on to /new: wait for where it settles
      await page.waitForURL((u) => !u.pathname.startsWith("/login"));
      await page.getByRole("heading").first().waitFor();
      await page.waitForTimeout(300);
      return page.url();
    }
    case "wait-for":
      await page.locator(rest).first().waitFor({ state: "visible" });
      return "visible";
    case "click":
      await page.locator(rest).first().click();
      return "ok";
    case "dblclick":
      await page.locator(rest).first().dblclick();
      return "ok";
    case "fill": {
      const [sel, ...text] = rest.split(" | ");
      await page.locator(sel).first().fill(text.join(" | "));
      return "ok";
    }
    case "press":
      await page.keyboard.press(rest);
      return "ok";
    case "screenshot": {
      const file = join(shots, `${rest || `shot-${++n}`}.png`);
      // The app fades panels in on every route change: finish CSS animations so nothing is caught half-transparent
      await page.screenshot({ path: file, animations: "disabled" });
      return file;
    }
    case "text":
      return (await page.locator(rest || "body").first().innerText()).slice(0, 1500);
    case "count":
      return String(await page.locator(rest).count());
    case "eval":
      return JSON.stringify(await page.evaluate(rest));
    case "url":
      return page.url();
    case "sleep":
      await page.waitForTimeout(Number(rest) || 500);
      return "ok";
    case "errors":
      return errors.length ? errors.join("\n") : "(none)";
    default:
      throw new Error(`unknown command: ${cmd}`);
  }
}

const rl = createInterface({ input: process.stdin });
for await (const raw of rl) {
  const line = raw.trim();
  if (!line || line.startsWith("#")) continue;
  try {
    out(`> ${line}\n${await run(line)}`);
  } catch (e) {
    failed++;
    out(`> ${line}\nERROR ${String(e.message).split("\n")[0]}`);
  }
}
const pageErrors = errors.filter((e) => e.startsWith("pageerror")).length;
await browser.close();
process.exit(failed || pageErrors ? 1 : 0);
