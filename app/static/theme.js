"use strict";

const themeButton = document.querySelector("#theme");
const prefersDark = matchMedia("(prefers-color-scheme: dark)").matches;
const savedTheme = localStorage.getItem("portfolio-theme");

function applyTheme(theme) {
  document.documentElement.dataset.theme = theme;
  themeButton.textContent = theme === "dark" ? "Light theme" : "Dark theme";
  themeButton.setAttribute("aria-label", `Switch to ${themeButton.textContent.toLowerCase()}`);
}

applyTheme(savedTheme === "light" || savedTheme === "dark" ? savedTheme : prefersDark ? "dark" : "light");

themeButton.addEventListener("click", () => {
  const theme = document.documentElement.dataset.theme === "dark" ? "light" : "dark";
  localStorage.setItem("portfolio-theme", theme);
  applyTheme(theme);
  document.dispatchEvent(new Event("themechange"));
});
