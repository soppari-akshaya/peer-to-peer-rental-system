// RentEase - Main JavaScript (Localized for India - INR & IST)
window.formatINR = function(amount) {
    const num = Number(amount) || 0;
    const isWhole = Math.abs(num - Math.round(num)) < 0.001;
    return new Intl.NumberFormat("en-IN", {
        style: "currency",
        currency: "INR",
        minimumFractionDigits: isWhole ? 0 : 2,
        maximumFractionDigits: isWhole ? 0 : 2
    }).format(num);
};

window.formatDateIN = function(isoStr) {
    if (!isoStr || !isoStr.includes("-")) return isoStr;
    const parts = isoStr.split("-");
    return `${parts[2]}/${parts[1]}/${parts[0]}`;
};

document.addEventListener("DOMContentLoaded", () => {
    // 1. Password Visibility Toggle
    const toggleButtons = document.querySelectorAll(".password-toggle-btn");
    toggleButtons.forEach(btn => {
        btn.addEventListener("click", (e) => {
            e.preventDefault();
            const targetId = btn.getAttribute("data-target");
            const input = document.getElementById(targetId);
            const icon = btn.querySelector("i");

            if (input) {
                if (input.type === "password") {
                    input.type = "text";
                    if (icon) {
                        icon.classList.remove("bi-eye");
                        icon.classList.add("bi-eye-slash");
                    }
                } else {
                    input.type = "password";
                    if (icon) {
                        icon.classList.remove("bi-eye-slash");
                        icon.classList.add("bi-eye");
                    }
                }
            }
        });
    });

    // 2. Interactive Role Selection Cards
    const roleCards = document.querySelectorAll(".role-option-card");
    const roleSelect = document.getElementById("role-select-field");

    if (roleCards.length > 0 && roleSelect) {
        const initialVal = roleSelect.value || "renter";
        roleCards.forEach(card => {
            if (card.dataset.role === initialVal) {
                card.classList.add("active");
            } else {
                card.classList.remove("active");
            }

            card.addEventListener("click", () => {
                roleCards.forEach(c => c.classList.remove("active"));
                card.classList.add("active");
                roleSelect.value = card.dataset.role;
            });
        });

        roleSelect.addEventListener("change", () => {
            roleCards.forEach(card => {
                if (card.dataset.role === roleSelect.value) {
                    card.classList.add("active");
                } else {
                    card.classList.remove("active");
                }
            });
        });
    }

    // 3. Auto-dismiss alerts after 6 seconds
    const alerts = document.querySelectorAll(".alert-dismissible");
    alerts.forEach(alert => {
        setTimeout(() => {
            if (typeof bootstrap !== "undefined" && bootstrap.Alert) {
                const bsAlert = bootstrap.Alert.getOrCreateInstance(alert);
                if (bsAlert) {
                    bsAlert.close();
                }
            }
        }, 6000);
    });

    // Global Light/Dark Theme Switcher with localStorage persistence
    initThemeToggle();
});

const THEME_STORAGE_KEY = "rentease_theme";

function applyTheme(theme) {
    const normalized = theme === "dark" ? "dark" : "light";
    document.documentElement.setAttribute("data-theme", normalized);
    document.documentElement.setAttribute("data-bs-theme", normalized);

    try {
        localStorage.setItem(THEME_STORAGE_KEY, normalized);
    } catch (e) {
        // Ignore storage restrictions
    }

    document.querySelectorAll("[data-theme-toggle]").forEach(btn => {
        const icon = btn.querySelector("[data-theme-icon]");
        const label = btn.querySelector("[data-theme-label]");
        if (normalized === "dark") {
            btn.setAttribute("aria-label", "Switch to Light Mode");
            btn.setAttribute("title", "Switch to Light Mode");
            if (icon) icon.className = "bi bi-sun-fill text-warning";
            if (label) label.textContent = "Light";
        } else {
            btn.setAttribute("aria-label", "Switch to Dark Mode");
            btn.setAttribute("title", "Switch to Dark Mode");
            if (icon) icon.className = "bi bi-moon-stars-fill";
            if (label) label.textContent = "Dark";
        }
    });
}

function initThemeToggle() {
    let saved = "light";
    try {
        saved = localStorage.getItem(THEME_STORAGE_KEY) || "light";
    } catch (e) {
        saved = "light";
    }
    applyTheme(saved);

    document.querySelectorAll("[data-theme-toggle]").forEach(btn => {
        btn.addEventListener("click", () => {
            const current = document.documentElement.getAttribute("data-theme") === "dark" ? "dark" : "light";
            applyTheme(current === "dark" ? "light" : "dark");
        });
    });
}
