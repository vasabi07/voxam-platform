#!/usr/bin/env node
/**
 * Render GK cards from the daily audit JSON.
 *
 * Usage:
 *   node render_cards.mjs                          # Today's date
 *   node render_cards.mjs 2026-04-09               # Specific date
 */

import { readFileSync, mkdirSync, existsSync } from "fs";
import { execSync } from "child_process";
import { join, dirname } from "path";
import { fileURLToPath } from "url";

const __dirname = dirname(fileURLToPath(import.meta.url));

const date = process.argv[2] || new Date().toISOString().split("T")[0];
const postOnly = true; // Only render post format

const auditPath = join(
  __dirname,
  "..",
  "..",
  "python",
  "tests",
  "gk_audit",
  `audit_${date}.json`
);
const outputDir = join(__dirname, "..", "output", date);

if (!existsSync(auditPath)) {
  console.error(`Audit file not found: ${auditPath}`);
  process.exit(1);
}

mkdirSync(outputDir, { recursive: true });

const audit = JSON.parse(readFileSync(auditPath, "utf-8"));
const nuggets = audit.final_nuggets || [];

if (nuggets.length === 0) {
  console.log("No nuggets found in audit file.");
  process.exit(0);
}

// Format date for display: "2026-04-09" -> "9 APRIL 2026"
function formatDate(dateStr) {
  const d = new Date(dateStr + "T00:00:00");
  const months = [
    "JANUARY", "FEBRUARY", "MARCH", "APRIL", "MAY", "JUNE",
    "JULY", "AUGUST", "SEPTEMBER", "OCTOBER", "NOVEMBER", "DECEMBER",
  ];
  return `${d.getDate()} ${months[d.getMonth()]} ${d.getFullYear()}`;
}

// Transform nugget JSON into GKCard props
function nuggetToProps(nugget, format) {
  // Use LLM-generated headline fields if available, otherwise fallback
  let headline = nugget.headline || "";
  let headlineAccent = nugget.headline_accent || "";

  if (!headline) {
    // Fallback: split title
    const title = nugget.title || "";
    const parts = title.split(/(?<=\.)\s+/);
    if (parts.length > 1) {
      headlineAccent = parts.pop();
      headline = parts.join(" ");
    } else {
      const words = title.split(" ");
      const splitAt = Math.ceil(words.length * 0.6);
      headline = words.slice(0, splitAt).join(" ");
      headlineAccent = words.slice(splitAt).join(" ");
    }
  }

  // Subtitle from first sentence of content
  const content = nugget.content || "";
  const firstSentence =
    content.match(/^[^.!?]+[.!?]/)?.[0] || content.slice(0, 150);

  // Category display
  const category = (nugget.category || "GENERAL")
    .toUpperCase()
    .replace(/&/g, ".")
    .replace(/\s+/g, " ");
  const typeTag = nugget.nugget_type === "static_gk" ? " . STATIC GK" : "";

  return {
    format,
    date: formatDate(date),
    category: category + typeTag,
    headline: headline.replace(/\\n/g, "\n"),
    headlineAccent,
    subtitle: nugget.stats ? undefined : firstSentence,
    stats: nugget.stats || undefined,
    factsLabel: nugget.facts_label || "KEY FACTS",
    facts: (nugget.key_facts || []).slice(0, 6),
    bottomLabel: nugget.bottom_label || "WHY THIS MATTERS FOR CLAT",
    bottomText: nugget.why_clat_relevant || "",
  };
}

console.log(`\nRendering ${nuggets.length} GK cards for ${date}`);
console.log(`Output: ${outputDir}\n`);

for (let i = 0; i < nuggets.length; i++) {
  const nugget = nuggets[i];
  const idx = String(i + 1).padStart(2, "0");
  const label = (nugget.title || "").slice(0, 40);

  // Render post format (1080x1080)
  const postProps = nuggetToProps(nugget, "post");
  const postOutput = join(outputDir, `post_${idx}.png`);
  const postPropsJson = JSON.stringify(postProps).replace(/'/g, "'\\''");

  try {
    execSync(
      `npx remotion still GKCardPost --props='${postPropsJson}' --output="${postOutput}" --log=error`,
      { cwd: __dirname, stdio: "pipe" }
    );
    console.log(`  [post] ${idx}. ${label}... OK`);
  } catch (e) {
    console.error(`  [post] ${idx}. ${label}... FAILED: ${e.message.slice(0, 100)}`);
  }
}

console.log(`\nDone. Cards saved to ${outputDir}`);
