
let phoneNumber = localStorage.getItem("hydroPhone") || "";


// ------------------------------
// HELPERS
// ------------------------------

function showStatus(message, elementId = "status-message") {
    const element = document.getElementById(elementId);
    if (element) element.textContent = message;
}

async function api(url, method = "GET", data = null) {
    const options = {
        method,
        headers: { "Content-Type": "application/json" }
    };

    if (data) options.body = JSON.stringify(data);

    const response = await fetch(url, options);
    const result = await response.json();

    if (!response.ok || result.success === false) {
        throw new Error(result.message || "Something went wrong.");
    }

    return result;
}

function getPhone() {
    const input = document.getElementById("phone");
    const phone = input.value.replace(/\D/g, "");

    const number = phone.startsWith("91") && phone.length === 12
        ? phone.slice(2)
        : phone;

    if (number.length !== 10) {
        throw new Error("Enter a valid 10-digit phone number.");
    }

    phoneNumber = number;
    localStorage.setItem("hydroPhone", number);

    return number;
}


// ------------------------------
// REMINDER SETTINGS
// ------------------------------


let remindersActive = false;

async function saveSettings() {
    try {
        const phone = getPhone();

        const result = await api("/api/reminders", "POST", {
            phone,
            interval: Number(document.getElementById("interval").value),
            start_time: document.getElementById("start-time").value,
            end_time: document.getElementById("end-time").value,
            consent: document.getElementById("consent").checked
        });

        remindersActive = true;
        updateReminderButton();

        showStatus(result.message);

        loadDashboard();
        loadHistory();

    } catch (error) {
        showStatus(error.message);
    }
}

async function toggleReminders() {
    try {
        const phone = getPhone();

        const result = await api("/api/reminders/toggle", "POST", {
            phone,
            active: !remindersActive
        });

        remindersActive = result.active;
        updateReminderButton();

        showStatus(result.message);

    } catch (error) {
        showStatus(error.message);
    }
}

function updateReminderButton() {
    const button = document.querySelector(".start-button");

    if (!button) return;

    button.textContent = remindersActive
        ? "⏸ Pause Reminders"
        : "▶ Resume Reminders";

    button.onclick = toggleReminders;
}



// ------------------------------
// WATER TRACKER
// ------------------------------

async function addWater(amount) {
    try {
        const phone = phoneNumber || getPhone();

        const result = await api("/api/water", "POST", {
            phone,
            amount_ml: amount
        });

        showStatus(result.message, "water-status");
        await loadDashboard();

    } catch (error) {
        showStatus(error.message, "water-status");
    }
}


// ------------------------------
// DAILY WATER GOAL
// ------------------------------

async function saveWaterGoal() {
    try {
        const phone = phoneNumber || getPhone();
        const goal = Number(document.getElementById("daily-goal").value);

        if (!Number.isInteger(goal) || goal < 500 || goal > 5000) {
            throw new Error("Choose a goal between 500 and 5000 ml.");
        }

        const result = await api("/api/water/goal", "POST", {
            phone,
            goal
        });

        showStatus(result.message, "water-status");
        await loadDashboard();

    } catch (error) {
        showStatus(error.message, "water-status");
    }
}


// ------------------------------
// LOAD DASHBOARD
// ------------------------------

async function loadDashboard() {
    if (!phoneNumber) return;

    try {
        const data = await api(
            `/api/water?phone=${encodeURIComponent(phoneNumber)}`
        );

        document.getElementById("water-total").textContent = data.total;
        document.getElementById("water-goal-label").textContent = data.goal;
        document.getElementById("water-progress").style.width =
            `${data.progress}%`;

        document.getElementById("water-percent").textContent =
            `${data.progress}% completed`;

        document.getElementById("streak-count").textContent = data.streak;

        document.getElementById("duck-mood-message").textContent =
            data.mood_message;

        const moodNames = {
            sleepy: "Sleepy Duck 🥺",
            hopeful: "Hopeful Duck 💗",
            happy: "Happy Duck 😊",
            celebrating: "Celebrating Duck 🎉"
        };

        document.getElementById("duck-mood").textContent =
            moodNames[data.mood] || "Hydration Duck 🦆";

        const goalInput = document.getElementById("daily-goal");
        goalInput.value = data.goal;

        const duck = document.querySelector(".duck-card img");
        if (duck) {
            duck.className = `duck-${data.mood}`;
        }

        renderWeekly(data.weekly, data.goal);
        renderAchievements(data.achievements);

    } catch (error) {
        console.error("Dashboard:", error.message);
    }
}


// ------------------------------
// WEEKLY PROGRESS
// ------------------------------

function renderWeekly(weekly, goal) {
    const container = document.getElementById("weekly-progress");
    container.innerHTML = "";

    weekly.forEach(day => {
        const item = document.createElement("div");
        item.className = "weekly-day";

        const label = document.createElement("span");
        label.textContent = day.day;

        const bar = document.createElement("div");
        bar.className = "weekly-bar";

        const fill = document.createElement("div");
        fill.className = "weekly-fill";

        const percent = Math.min(
            100,
            Math.round(day.amount / Math.max(1, goal) * 100)
        );

        fill.style.height = day.completed ? "100%" : `${percent}%`;

        bar.appendChild(fill);

        const amount = document.createElement("small");
        amount.textContent = `${day.amount} ml`;

        item.append(label, bar, amount);
        container.appendChild(item);
    });
}


// ------------------------------
// ACHIEVEMENTS
// ------------------------------

function renderAchievements(achievements) {
    const container = document.getElementById("achievement-list");
    container.innerHTML = "";

    achievements.forEach(item => {
        const card = document.createElement("div");
        card.className = item.unlocked
            ? "achievement unlocked"
            : "achievement locked";

        const icon = document.createElement("span");
        icon.textContent = item.unlocked ? "🏆" : "🔒";

        const details = document.createElement("div");

        const title = document.createElement("strong");
        title.textContent = item.name;

        const description = document.createElement("p");
        description.textContent = item.description;

        details.append(title, description);
        card.append(icon, details);
        container.appendChild(card);
    });
}


// ------------------------------
// DUCK ENCOURAGEMENT
// ------------------------------

function randomMessage() {
    const messages = [
        "You're doing amazing! Keep sipping! 💗",
        "The duck believes in you! 🦆",
        "One more glass, pretty girl! 🎀",
        "Stay hydrated and keep shining! ✨",
        "Your favourite duck is cheering for you! ♡"
    ];

    document.getElementById("duck-mood-message").textContent =
        messages[Math.floor(Math.random() * messages.length)];
}


// ------------------------------
// REMINDER HISTORY
// ------------------------------

async function loadHistory() {
    if (!phoneNumber) {
        const input = document.getElementById("phone");
        if (!input.value.trim()) return;

        try {
            getPhone();
        } catch {
            return;
        }
    }

    try {
        const data = await api(
            `/api/reminders/history?phone=${encodeURIComponent(phoneNumber)}`
        );

        const container = document.getElementById("history-list");
        container.innerHTML = "";

        if (!data.history.length) {
            container.textContent = "No reminders recorded yet. 💗";
            return;
        }

        data.history.forEach(log => {
            const item = document.createElement("div");
            item.className = "history-item";

            const message = document.createElement("p");
            message.textContent = log.message;

            const status = document.createElement("span");
            status.className = `history-status ${log.status}`;
            status.textContent = log.status;

            const time = document.createElement("small");
            time.textContent = log.attempted_at
                ? new Date(log.attempted_at).toLocaleString()
                : "";

            item.append(message, status, time);

            if (log.error) {
                const error = document.createElement("small");
                error.textContent = log.error;
                item.appendChild(error);
            }

            container.appendChild(item);
        });

    } catch (error) {
        showStatus(error.message);
    }
}


// ------------------------------
// PERSONAL SURPRISES
// ------------------------------

async function getSurprise() {
    try {
        const data = await api("/api/surprise");

        document.getElementById("surprise-message").textContent =
            data.message;

    } catch (error) {
        console.error("Surprise:", error.message);
    }
}


// LOAD SAVED REMINDER STATUS

async function loadReminderStatus() {
    if (!phoneNumber) return;

    try {
        const data = await api(
            `/api/reminders/status?phone=${encodeURIComponent(phoneNumber)}`
        );

        remindersActive = data.active;

        document.getElementById("consent").checked = data.consent;

        updateReminderButton();

    } catch (error) {
        console.log("Reminder status:", error.message);
    }
}


// ------------------------------
// INITIALIZE
// ------------------------------

document.addEventListener("DOMContentLoaded", () => {
    const input = document.getElementById("phone");

    if (phoneNumber) {
        input.value = phoneNumber;

        loadDashboard();
        loadHistory();
        loadReminderStatus();
    }
});
