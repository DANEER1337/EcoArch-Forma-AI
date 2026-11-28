const dialog = document.getElementById("confirmAction");
const titleElement = document.getElementById("confirmTitle");
const messageElement = document.getElementById("confirmMessage");
const acceptButton = document.getElementById("confirmAccept");
const cancelButton = document.getElementById("confirmCancel");
let awaitingDecision = false;

// Every risky action captures its own target. A second tap cannot replace an open question.
window.EcoArchConfirm = function ({ title, message, confirmLabel, cancelLabel = "Отмена", danger = false }) {
  if (awaitingDecision) return Promise.resolve(false);
  if (typeof dialog.showModal !== "function") {
    return Promise.resolve(window.confirm(title + "\n\n" + message));
  }
  titleElement.textContent = title;
  messageElement.textContent = message;
  acceptButton.textContent = confirmLabel;
  cancelButton.textContent = cancelLabel;
  dialog.toggleAttribute("data-danger", danger);
  dialog.returnValue = "cancel";
  awaitingDecision = true;
  return new Promise((resolve) => {
    dialog.addEventListener("close", () => {
      awaitingDecision = false;
      resolve(dialog.returnValue === "accept");
    }, { once: true });
    dialog.showModal();
    cancelButton.focus({ preventScroll: true });
  });
};

window.addEventListener("popstate", () => {
  if (dialog.open) dialog.close("cancel");
});
