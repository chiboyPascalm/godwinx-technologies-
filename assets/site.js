(() => {
  "use strict";

  const year = document.getElementById("year");
  if (year) year.textContent = String(new Date().getFullYear());

  const contactForm = document.querySelector(".contact-form");

  if (contactForm) {
    const status = document.getElementById("contact-form-status");
    const submitButton = contactForm.querySelector('button[type="submit"]');

    contactForm.addEventListener("submit", () => {
      if (status) {
        status.textContent =
          "Submitting your message to the delivery service…";
      }

      if (submitButton) {
        submitButton.disabled = true;
        submitButton.textContent = "Submitting…";
      }
    });
  }

  const toggle = document.querySelector(".menu-toggle");
  const nav = document.getElementById("primary-navigation");

  if (!toggle || !nav) return;

  function closeMenu() {
    toggle.setAttribute("aria-expanded", "false");
    toggle.setAttribute("aria-label", "Open navigation");
    nav.classList.remove("is-open");
  }

  toggle.addEventListener("click", () => {
    const opening = toggle.getAttribute("aria-expanded") !== "true";
    toggle.setAttribute("aria-expanded", String(opening));
    toggle.setAttribute(
      "aria-label",
      opening ? "Close navigation" : "Open navigation"
    );
    nav.classList.toggle("is-open", opening);
  });

  nav.querySelectorAll("a").forEach(link => {
    link.addEventListener("click", closeMenu);
  });

  document.addEventListener("keydown", event => {
    if (event.key === "Escape") closeMenu();
  });

  document.addEventListener("click", event => {
    if (!toggle.contains(event.target) && !nav.contains(event.target)) {
      closeMenu();
    }
  });

  window.addEventListener("resize", () => {
    if (window.innerWidth > 800) closeMenu();
  });
})();
