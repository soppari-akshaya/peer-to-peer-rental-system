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
});
