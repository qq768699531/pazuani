"use strict";

const form = document.getElementById("form");
const message = document.getElementById("message");
const password = document.getElementById("password");
const cancel = document.getElementById("cancel");
let channel = null;
let allowed = [];
form.hidden = true;
cancel.disabled = true;

fetch("/api/login-config", {cache: "no-store"}).then(response => {
    if (!window.isSecureContext) throw new Error("Secure context required");
    if (!response.ok) throw new Error("Configuration unavailable");
    return response.json();
}).then(config => {
    allowed = [location.origin, ...config.origins];
    message.textContent = "Waiting for the game.";
    window.parent.postMessage({type: "pazuani-ready"}, "*");
}).catch(() => { message.textContent = "Unable to load service configuration."; });

window.addEventListener("message", event => {
    if (channel || event.source !== window.parent || !allowed.includes(event.origin) ||
        !event.data || event.data.type !== "pazuani-init" ||
        !/^[0-9a-f]{32}$/.test(event.data.nonce)) return;
    channel = {target: event.source, origin: event.origin, nonce: event.data.nonce};
    channel.target.postMessage({type: "pazuani-ack", nonce: channel.nonce}, channel.origin);
    form.hidden = false;
    cancel.disabled = false;
    message.textContent = "Enter your account and password.";
    document.getElementById("username").focus();
});

cancel.addEventListener("click", () => {
    if (channel) channel.target.postMessage({type: "pazuani-cancel", nonce: channel.nonce}, channel.origin);
    channel = null;
    form.hidden = true;
    password.value = "";
});

form.addEventListener("submit", async event => {
    event.preventDefault();
    if (!channel || !form.reportValidity()) return;
    const action = event.submitter.value;
    const body = JSON.stringify({username: document.getElementById("username").value, password: password.value});
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), 15000);
    for (const button of form.querySelectorAll("button")) button.disabled = true;
    message.textContent = "Connecting...";
    try {
        const response = await fetch(action === "register" ? "/api/accounts" : "/api/sessions", {
            method: "POST", headers: {"Content-Type": "application/json"}, body, cache: "no-store", signal: controller.signal
        });
        const data = await response.json();
        if (!response.ok) {
            message.textContent = response.status === 409 ? "Account already exists." :
                response.status === 401 ? "Incorrect account or password." : "Request failed.";
        } else if (action === "register") {
            message.textContent = "Account created. Please log in.";
        } else if (channel) {
            channel.target.postMessage({type: "pazuani-login", nonce: channel.nonce, account: data}, channel.origin);
            channel = null;
            form.hidden = true;
        }
    } catch {
        message.textContent = "Connection failed.";
    } finally {
        clearTimeout(timeout);
        password.value = "";
        for (const button of form.querySelectorAll("button")) button.disabled = false;
    }
});
