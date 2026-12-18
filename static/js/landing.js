"use strict";

const LANDING_SECTIONS = ["#product", "#features", "#how-it-works", "#technology", "#ml-results"];

async function showLandingResults(container) {
  let report;
  try {
    report = await api("/api/model/report");
  } catch {
    container.textContent = "Saved evaluation results could not be loaded.";
    return;
  }

  const validation = report.improved;
  const selected = validation?.models?.[validation.selected_model];
  const independent = report.final?.fresh_test?.improved;
  const score = value => Number.isFinite(value) ? value.toFixed(3) : "Unavailable";
  const count = value => Number.isInteger(value) ? value.toLocaleString("en-US") : "Unavailable";
  const metric = (label, value) => `<div><dt>${label}</dt><dd>${value}</dd></div>`;
  const modelScores = ["Logistic Regression", "Multinomial Naive Bayes", "Dummy baseline"]
    .filter(name => Number.isFinite(validation?.models?.[name]?.cv_macro_f1))
    .map(name => barRow(name, validation.models[name].cv_macro_f1, 3)).join("");
  const classScores = Object.entries(independent?.per_class || {})
    .filter(([, metrics]) => Number.isFinite(metrics["f1-score"]))
    .map(([label, metrics]) => barRow(label, metrics["f1-score"], 2)).join("");

  container.innerHTML = `<div class="landing-results-grid">
    <div class="landing-result-block">
      <h4>Repository-grouped cross-validation</h4>
      ${selected ? `<p>${count(validation.quality?.usable ?? validation.train_size)} usable labelled issues across ${count(validation.quality?.repositories)} training repositories.</p>
        <dl>${metric(`${esc(validation.selected_model)} · selected Macro F1`, score(selected.cv_macro_f1))}</dl>
        ${modelScores ? `<p>Cross-validation Macro F1 by model</p>${modelScores}` : ""}` : "<p>No saved repository-grouped validation results are available.</p>"}
    </div>
    <div class="landing-result-block">
      <h4>Independent test · unseen repositories</h4>
      ${independent ? `<p>${count(independent.size)} evaluated issues from repositories excluded from training.</p>
        <dl class="landing-key-metrics">
          ${metric("Accuracy", Number.isFinite(independent.accuracy) ? (independent.accuracy * 100).toFixed(1) + "%" : "Unavailable")}
          ${metric("Macro F1", score(independent.macro_f1))}
          ${metric("Weighted F1", score(independent.weighted_f1))}
        </dl>
        ${classScores ? `<p>Independent test F1 by category</p>${classScores}` : ""}` : "<p>No saved independent test results are available.</p>"}
    </div>
  </div>`;
}

function barRow(label, value, digits) {
  const name = esc(label);
  return `<div class="landing-chart"><span>${name}</span><meter min="0" max="1" value="${value}" aria-label="${name} F1"></meter><strong>${value.toFixed(digits)}</strong></div>`;
}

function landing(hash) {
  let page = $(".land");
  if (!page) {
    $("#root").replaceChildren($("#landing-template").content.cloneNode(true));
    page = $(".land");
    const nav = $(".landing-nav", page);
    const menu = $(".landing-menu", nav);
    const setOpen = open => {
      nav.dataset.menuOpen = String(open);
      menu.setAttribute("aria-expanded", String(open));
    };
    menu.addEventListener("click", () => setOpen(menu.getAttribute("aria-expanded") !== "true"));
    nav.addEventListener("keydown", event => {
      if (event.key === "Escape" && menu.getAttribute("aria-expanded") === "true") {
        setOpen(false);
        menu.focus();
      }
    });
    $(".landing-links", nav).addEventListener("click", event => {
      if (event.target.closest("a") && menu.getAttribute("aria-expanded") === "true") {
        setOpen(false);
        menu.focus();
      }
    });
    if (!window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
      const cards = $("#features .landing-grid", page);
      const observer = new IntersectionObserver(([entry]) => {
        if (entry.isIntersecting) {
          cards.classList.add("features-enter");
          observer.disconnect();
        }
      }, { threshold: 0.12 });
      observer.observe(cards);
    }
    showLandingResults($(".landing-results-data", page));
  }
  for (const link of $$(".landing-links a", page)) {
    if (link.getAttribute("href") === (hash === "#ml-results" ? "#technology" : hash)) link.setAttribute("aria-current", "location");
    else link.removeAttribute("aria-current");
  }
  if (LANDING_SECTIONS.includes(hash)) $(hash, page).scrollIntoView({ block: "start" });
  else window.scrollTo(0, 0);
}
