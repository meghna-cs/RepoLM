"use strict";

const pages = [
  ["overview", "Overview"], ["insights", "Repository Insights"], ["explorer", "Issue Explorer"],
  ["duplicates", "Duplicate Detection"], ["clusters", "Issue Clusters"],
  ["priority", "Priority Analysis"], ["triage", "AI Triage"],
];
const frame = document.querySelector("iframe");
const find = selector => frame.contentDocument.querySelector(selector);
const hash = () => frame.contentWindow.location.hash;

function check(condition, message) {
  if (!condition) throw new Error(message);
}

async function waitFor(description, predicate) {
  const deadline = Date.now() + 12000;
  while (Date.now() < deadline) {
    if (predicate()) return;
    await new Promise(resolve => setTimeout(resolve, 30));
  }
  throw new Error(`Timed out waiting for ${description} at ${hash()}`);
}

const search = () => waitFor("repository search", () => hash() === "#/search" && find("#connect"));
const heading = title => waitFor(title, () => find("main h1")?.textContent === title);

async function open(route, title) {
  find(`nav a[href="#/${route}"]`).click();
  await heading(title);
  check(find("nav [aria-current=page]")?.getAttribute("href") === "#/" + route, "Wrong active link");
}

async function followSection(selector, target) {
  const link = find(selector);
  check(link, `Missing section link ${selector}`);
  link.click();
  await waitFor(`scroll to ${target}`, () => {
    const top = find(target)?.getBoundingClientRect().top;
    return hash() === target && top >= 65 && top <= 105;
  });
  check(find(`.landing-links [aria-current="location"]`).hash === (target === "#ml-results" ? "#technology" : target), "Wrong active landing link");
}

async function verifyLanding() {
  check(find("main h1").textContent.startsWith("Your repository has thousands of stories."), "Missing landing hero");
  check(frame.contentDocument.title.startsWith("RepoLM"), "Incorrect browser title");
  check(find('link[rel="icon"]').getAttribute("href").endsWith("/favicon.svg"), "Missing branded favicon");
  check(!find(".sidebar") && !find("#connect"), "Landing page contains app controls");
  check(find("#product figcaption").textContent.includes("Illustrative product preview — example data"), "Workspace preview lacks a sample-data label");
  check(find(".landing-intelligence figcaption").textContent.includes("Illustrative example data"), "Analytics preview lacks a sample-data label");
  const report = await fetch("/api/model/report").then(response => response.json());
  await waitFor("evaluation summary", () => find(".landing-results-grid"));
  const results = find(".landing-results-data").textContent;
  const validation = report.improved;
  const final = report.final?.fresh_test?.improved;
  if (validation) {
    check(results.includes(validation.models[validation.selected_model].cv_macro_f1.toFixed(3)), "Wrong validation F1");
    check(results.includes(validation.quality.usable.toLocaleString("en-US")), "Wrong training issue count");
    check(results.includes(`${validation.quality.repositories} training repositories`), "Wrong training repository count");
  }
  if (final) {
    for (const value of [final.size.toLocaleString("en-US"), (final.accuracy * 100).toFixed(1) + "%", final.macro_f1.toFixed(3), final.weighted_f1.toFixed(3)]) {
      check(results.includes(value), `Missing test result ${value}`);
    }
    const classRows = [...frame.contentDocument.querySelectorAll(".landing-result-block:last-child .landing-chart")];
    for (const [label, metrics] of Object.entries(final.per_class)) {
      check(classRows.some(row => row.firstElementChild.textContent === label &&
        row.lastElementChild.textContent === metrics["f1-score"].toFixed(2)), `Wrong test F1 for ${label}`);
    }
  } else {
    check(results.includes("No saved independent test results"), "Missing unavailable-results message");
  }

  for (const target of ["#product", "#features", "#how-it-works", "#technology"]) {
    await followSection(`.landing-links a[href="${target}"]`, target);
    await followSection(`.landing-footer a[href="${target}"]`, target);
  }
  await followSection('.landing-footer a[href="#ml-results"]', "#ml-results");
  await followSection('.landing-hero a[href="#features"]', "#features");
  check(find(".landing-header").getBoundingClientRect().top === 0, "Landing header is not sticky");
  check(find("html").scrollWidth <= 1100, "Desktop landing overflows");
  frame.style.width = "760px";
  await waitFor("tablet layout", () => frame.contentWindow.innerWidth === 760);
  check(find("html").scrollWidth <= 760, "Tablet landing overflows");
  frame.style.width = "360px";
  await waitFor("mobile landing menu", () => find(".landing-menu").getBoundingClientRect().width > 0);
  check(find(".landing-links").getBoundingClientRect().height === 0, "Mobile menu starts open");
  find(".landing-menu").click();
  check(find(".landing-menu").getAttribute("aria-expanded") === "true", "Mobile menu did not open");
  await followSection('.landing-links a[href="#product"]', "#product");
  check(find(".landing-menu").getAttribute("aria-expanded") === "false", "Mobile menu did not close after navigation");
  check(find("html").scrollWidth <= 360, "Mobile landing overflows");
  frame.style.width = "1100px";
}

async function run() {
  frame.src = "/";
  await waitFor("landing page", () => find(".landing-header a[href='#/search']"));
  await verifyLanding();
  for (const selector of [".landing-hero", ".landing-final", ".landing-footer"]) {
    find(`${selector} a[href="#/search"]`).click();
    await search();
    find(".sidebar .brand").click();
    await waitFor("landing page", () => find(".landing-header"));
  }
  find(".landing-header a[href='#/search']").click();
  await search();
  check(find("main h1").textContent === "Repository Search", "Open App did not show repository search");
  check(find(".back-search").hidden, "Back button appeared before a repository was analysed");
  const disabled = [...frame.contentDocument.querySelectorAll("nav [aria-disabled=true]")];
  check(disabled.map(link => link.textContent).join("|") === pages.map(([, title]) => title).join("|"), "Wrong workspace order");
  for (const link of disabled) {
    check(link.title === "Connect a repository to access this section.", "Missing tooltip");
    link.click();
    check(hash() === "#/search", "Disabled link changed the route");
  }
  for (const [route] of pages) {
    frame.contentWindow.location.hash = "/"+ route;
    await search();
  }
  await open("model", "Model Lab");
  const savedReport = await fetch("/api/model/report").then(response => response.json());
  if (savedReport.final?.fresh_test?.improved) {
    check(find("#independent-test"), "Model Lab is missing the independent test summary");
    check(!find("main").textContent.includes("Same 1232 issues for both models"), "Model Lab shows an unsupported comparison");
  }
  await open("settings", "Data & Settings");
  check(!find("#connect"), "Settings has a duplicate connection form");
  find('main a[href="#/search"]').click();
  await search();

  const input = find("#connect input");
  input.value = "test/missing";
  find("#connect").requestSubmit();
  check(find("#connect-controls").disabled && find("#connect-progress").textContent, "Missing pending state");
  check(find("nav [aria-disabled=true]"), "Pending connection enabled the workspace");
  await waitFor("connection error", () => find("#connect-error")?.textContent);
  check(hash() === "#/search" && !find('nav a[href="#/overview"]'), "Failure enabled the workspace");

  input.value = "test/empty";
  find("#connect").requestSubmit();
  await heading("Overview");
  check(hash() === "#/overview" && find("main").textContent.includes("0 issues"), "Empty repo did not activate");
  check(find('main a[href="https://github.com/test/empty"]'), "Overview omitted the repository URL");
  check(!find("nav [aria-disabled=true]"), "Successful connection left disabled links");
  await open("insights", "Repository Insights");
  const original = frame.contentDocument;
  frame.contentWindow.location.reload();
  await waitFor("refresh", () => frame.contentDocument !== original);
  await heading("Repository Insights");
  check(hash() === "#/insights", "Refresh lost the active route");
  find(".sidebar .brand").click();
  await waitFor("landing with a saved repository", () => find(".landing-header"));
  find(".landing-header a[href='#/search']").click();
  await heading("Overview");
  check(find("main").textContent.includes("test/empty"), "Reopening the app lost the saved repository");

  for (const [route, title] of pages) {
    await open(route, title);
    check(find(".sidebar .brand").textContent === "RepoLM", "Incorrect workspace branding");
    find(".back-search").click();
    await search();
    check(!find('nav a[href="#/overview"]'), "Workspace still active after leaving");
    find('[data-action="synthetic"]').click();
    await heading("Overview");
    check(find("main").textContent.includes("synthetic/demo-app"), "Repository context did not change");
  }

  frame.style.width = "360px";
  await waitFor("mobile menu", () => find(".sidebar-toggle").getBoundingClientRect().width > 0);
  check(find("nav").getBoundingClientRect().height === 0, "Mobile menu starts expanded");
  find(".sidebar-toggle").click();
  check(find(".sidebar-toggle").getAttribute("aria-expanded") === "true", "Mobile menu did not open");
  await open("explorer", "Issue Explorer");
  check(find(".sidebar-toggle").getAttribute("aria-expanded") === "false", "Mobile navigation did not close the menu");
  find(".sidebar-toggle").click();
  check(find(".back-search").getBoundingClientRect().width > 0, "Mobile Back to Repository Search is hidden");
  find(".back-search").click();
  await search();
  find(".sidebar-toggle").click();
  check(find("nav [aria-disabled=true]") && find('nav a[href="#/settings"]'), "Mobile menu lost a navigation section");
  check(frame.contentDocument.documentElement.scrollWidth <= 360, "Mobile page overflows horizontally");
}

run().then(
  () => fetch("/__browser_result", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ ok: true }) }),
  error => fetch("/__browser_result", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ error: error.message }) }),
);
