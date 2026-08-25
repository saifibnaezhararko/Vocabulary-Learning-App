const root = document.documentElement;
const stored = localStorage.getItem("theme") || "light";
if (stored === "dark") {
  root.classList.add("dark");
}

document.getElementById("theme-toggle")?.addEventListener("click", () => {
  const isDark = root.classList.toggle("dark");
  localStorage.setItem("theme", isDark ? "dark" : "light");
});
