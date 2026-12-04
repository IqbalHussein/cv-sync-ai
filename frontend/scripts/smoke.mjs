// Playwright smoke test. Starts nothing itself: run `npm run start` (fixture build) first.
//   BASE_URL=http://localhost:3000 node scripts/smoke.mjs
import { createRequire } from "node:module";
import { execSync } from "node:child_process";
import path from "node:path";
import fs from "node:fs";
import { fileURLToPath } from "node:url";

// Playwright is preinstalled globally; fall back to the global root when it is not a local dependency.
let playwright;
try {
  playwright = createRequire(import.meta.url)("playwright");
} catch {
  const root = execSync("npm root -g").toString().trim();
  playwright = createRequire(path.join(root, "x.js"))("playwright");
}
const { chromium } = playwright;

const here = path.dirname(fileURLToPath(import.meta.url));
const BASE = process.env.BASE_URL ?? "http://localhost:3000";
const SHOTS = path.resolve(here, "../screenshots");
const RESUME = path.resolve(here, "../../data/resume.txt");
fs.mkdirSync(SHOTS, { recursive: true });

const POSTING = `Backend Engineer, Platform
Northwind Labs

What you'll do
- Build and operate Python services on Kubernetes in AWS

Requirements
- 2+ years building production backend services in Python
- Experience with Docker and Kubernetes
- Familiarity with AWS
- Strong SQL / PostgreSQL

Nice to have
- CI/CD pipelines
- Terraform`;

const viewports = [
  { name: "desktop", width: 1440, height: 900 },
  { name: "mobile", width: 390, height: 844 },
];
const schemes = ["light", "dark"];

const browser = await chromium.launch();
const errors = [];

for (const vp of viewports) {
  for (const scheme of schemes) {
    const ctx = await browser.newContext({
      viewport: { width: vp.width, height: vp.height },
      deviceScaleFactor: 1,
      colorScheme: scheme,
    });
    const page = await ctx.newPage();
    page.on("pageerror", (e) => errors.push(`${vp.name}/${scheme}: ${e.message}`));
    page.on("console", (m) => m.type() === "error" && errors.push(`${vp.name}/${scheme}: ${m.text()}`));
    const shot = (n) => page.screenshot({ path: path.join(SHOTS, `${vp.name}-${scheme}-${n}.png`) });

    // Onboarding
    await page.goto(BASE);
    await page.getByText("Drop your resume").waitFor();
    await shot("01-onboarding");
    await page.locator('input[type="file"]').setInputFiles(RESUME);

    // First job via pasted text
    await page.getByRole("heading", { name: "Add your first job" }).waitFor();
    await shot("02-first-job");
    await page.getByRole("tab", { name: "Paste text" }).click();
    await page.getByLabel("Posting text").fill(POSTING);
    await page.getByRole("main").getByRole("button", { name: "Add job" }).click();
    await page.getByRole("heading", { name: "Jobs", exact: true }).waitFor();

    // A company board adds more jobs
    await page.getByRole("main").getByRole("button", { name: "Add job" }).first().click();
    await page.getByRole("dialog").waitFor();
    await shot("03a-add-job-dialog");
    await page.getByRole("tab", { name: "Company job board" }).click();
    await page.getByLabel("Link to a company's job board").fill("https://jobs.lever.co/example");
    await page.getByRole("dialog").getByRole("button", { name: "Add job" }).click();
    await page.getByText("Added 3 jobs").waitFor();
    await page.getByRole("button", { name: "Done" }).click();
    await page.waitForTimeout(500);
    await shot("03-jobs-unchecked");

    await page.getByRole("button", { name: "Check fit for all" }).click();
    await page.getByText("must-have gap").first().waitFor({ timeout: 15000 });
    await page.waitForTimeout(2500);
    await shot("04-jobs-checked");

    // Job detail: hover a requirement
    await page.getByRole("link", { name: "Backend Engineer, Platform" }).first().click();
    await page.getByRole("tab", { name: "Fit" }).waitFor();
    await page.waitForTimeout(300);
    await shot("05-job-unchecked");
    const hasReport = await page.getByText("Must-have").count();
    if (!hasReport) {
      await page.getByRole("button", { name: "Check fit" }).click();
    }
    await page.getByText("Must-have", { exact: true }).waitFor({ timeout: 15000 });
    await page.getByRole("button", { name: /Strong SQL/ }).hover();
    await page.waitForTimeout(700);
    await shot("06-fit-hover");
    await page.getByRole("button", { name: /Strong SQL/ }).click();
    await page.mouse.move(0, 0);
    await page.waitForTimeout(400);
    await shot("07-fit-expanded");

    // Tailor
    await page.getByRole("tab", { name: "Tailor" }).click();
    await shot("08-tailor-empty");
    await page.getByRole("button", { name: "Tailor my resume" }).click();
    await page.getByRole("button", { name: "Accept all without warnings" }).waitFor({ timeout: 15000 });
    await page.getByRole("button", { name: "Accept all without warnings" }).click();
    await page.waitForTimeout(300);
    await shot("09-tailor");
    await page.locator("mark.flag-mark").first().focus();
    await page.waitForTimeout(400);
    await shot("10-tailor-flag-tooltip");

    // Cover letter
    await page.getByRole("tab", { name: "Cover letter" }).click();
    await page.getByRole("button", { name: "Write cover letter" }).click();
    await page.getByLabel("Cover letter text").waitFor({ timeout: 15000 });
    await page.waitForTimeout(300);
    await shot("11-cover");

    // Learn next
    await page.getByRole("link", { name: "Learn next" }).first().click();
    await page.getByRole("heading", { name: "AWS" }).waitFor({ timeout: 15000 });
    await page.waitForTimeout(300);
    await shot("12-learn");

    // My resume
    await page.getByRole("link", { name: "My resume" }).first().click();
    await page.getByRole("heading", { name: "My resume" }).waitFor();
    await shot("13-resume");

    // horizontal overflow check
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
    if (overflow > 0) errors.push(`${vp.name}/${scheme}: horizontal overflow ${overflow}px`);

    await ctx.close();
  }
}
await browser.close();

if (errors.length) {
  console.error("Problems:\n" + errors.join("\n"));
  process.exit(1);
}
console.log(`Smoke test passed. Screenshots in ${SHOTS}`);
