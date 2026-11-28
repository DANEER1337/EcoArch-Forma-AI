import "./confirmation.js";

const $ = (id) => document.getElementById(id);
const categories = ["Доступность маршрута", "Покрытие и отвод воды", "Тень и места отдыха", "Озеленение и полив", "Малые архитектурные формы"];
const options = ["Не проверено", "В порядке", "Есть проблема"];
const fields = ["title", "city", "sun", "details", "question", "notes"];
const contextFields = fields.filter((field) => field !== "notes");
const photoSamples = {
  park: { path: "/example-park.jpg", title: "Скамейки в сквере", city: "Вашингтон",
    details: "Оценить подход к ряду скамеек, состояние покрытия и удобство места отдыха. Что стоит измерить на месте?" },
  yard: { path: "/example-courtyard.jpg", title: "Двор после дождя", city: "",
    details: "На асфальте перед домом видны лужи. Оценить пешеходный проход и предложить, что проверить для отвода воды." },
  bench: { path: "/example-bench-study.jpg", title: "Двор со скамейкой", city: "",
    details: "Оценить подход к скамейке на учебной иллюстрации. Как сохранить дерево и какие замеры понадобились бы на таком участке?" },
};
// Exact size of the archived JPEG. Only possible matches need the reference image.
const benchDataLength = "data:image/jpeg;base64,".length + 4 * Math.ceil(416772 / 3);
let benchReference = null;
let cityEdited = false;
const maxAnalyses = 100;
const maxRecordBytes = 25 * 1024 * 1024;
const recordReserveBytes = 2 * 1024 * 1024;
const encodedSize = (value) => new TextEncoder().encode(JSON.stringify(value)).length;
const legacyPhotoModel = "nvidia/nemotron-3.5-super-vl:free";
const legacyTextModel = "nvidia/nemotron-3-ultra-550b-a55b:free";
let activeModels = { photo: "", text: "" };
const topicQuestions = {
  general: "",
  materials: "Сравни до двух материалов для этого объекта или покрытия: пригодность к условиям, удобство обслуживания, ограничения и проверки перед выбором.",
  plants: "Предложи до трёх вариантов озеленения с учётом города и света. Укажи необходимые условия, уход и что уточнить перед подбором растений.",
  forms: "Какие малые архитектурные формы здесь нужны? Объясни размещение, удобство подхода, обслуживание и что проверить до установки.",
};
const workspace = document.querySelector(".workspace");
const stages = [
  { route: "captureTitle", panel: "capturePanel", link: "stageCapture", heading: "captureTitle" },
  { route: "analysisTitle", panel: "analysisPanel", link: "stageAnalyze", heading: "analysisTitle" },
  { route: "manualReview", panel: "reviewPanel", link: "stageReview", heading: "reviewTitle" },
];
const routes = new Set(["home", "work", "archive", ...stages.map((stage) => stage.route)]);
const pending = new Map();
const draftLocks = new Map();
let pendingChanges = 0;
let pendingRequest = null;
let card = newCard();
let stream = null;
let cameraGeneration = 0;
let imageGeneration = 0;
let aiAvailability = "checking";
let statusRequest = false;
let busy = false;
let saveTimer;
let saving;
let navigating = false;
let recordList = [];
let listRequest = false;
let listChanges = 0;
let reporting = false;
let customQuestionDraft = "";
let visitedEditor = false;
let lastStage = "captureTitle";
let reviewFrom = "analysisTitle";
let visibleRoute = "home";
let routeRevision = 0;
let queuedVisit = null;

function currentRoute() {
  const route = location.hash.slice(1);
  return routes.has(route) ? route : "home";
}

function routeState() {
  return { ecoarch: { id: card.id, localId: card.localId, empty: !card.version && !card.change && !card.photo,
    lastStage, reviewFrom, visitedEditor } };
}

function rememberEntry() {
  history.replaceState(routeState(), "");
}

function notify(message, error = false, target = "status") {
  if ($(target).textContent !== message) $(target).textContent = message;
  $(target).toggleAttribute("data-error", error);
}

const photoNotice = (message, error) => notify(message, error, "photoStatus");
const analysisNotice = (message, error) => notify(message, error, "analysisStatus");
const followupNotice = (message, error) => notify(message, error, "followupStatus");
const saveNotice = (message, error) => {
  notify(message, error, "saveState");
  updateWorkflow();
};
const journalNotice = (message, error) => notify(message, error, "journalState");

const selects = categories.map((category) => {
  const label = document.createElement("label");
  label.className = "check";
  label.textContent = category;
  const select = document.createElement("select");
  for (const option of options) select.add(new Option(option));
  label.append(select);
  $("checks").append(label);
  return select;
});

function showScreen(moveFocus = true) {
  const route = currentRoute();
  visibleRoute = route;
  const stage = route === "work" ? stages[0] : stages.find((item) => item.route === route);
  const screen = stage ? "work" : route === "archive" ? "archive" : "home";
  if (stage !== stages[0] && !$("work").hidden && !$("capturePanel").hidden) imageGeneration++;
  document.body.dataset.screen = screen;
  if (stage !== stages[0] && !$("closeCamera").hidden) {
    stopCamera();
    photoNotice("");
  }
  for (const id of ["home", "work", "archive"]) $(id).hidden = id !== screen;
  if (stage) {
    visitedEditor = true;
    lastStage = stage.route;
    $("stepPosition").textContent = `Шаг ${stages.indexOf(stage) + 1} из ${stages.length}`;
    for (const item of stages) {
      $(item.panel).hidden = item !== stage;
      if (item === stage) $(item.link).setAttribute("aria-current", "step");
      else $(item.link).removeAttribute("aria-current");
    }
  }
  const names = { captureTitle: "Вернуться к участку", analysisTitle: "Вернуться к разбору", manualReview: "Вернуться к отчёту" };
  $("workLink").setAttribute("href", "#" + lastStage);
  $("workLinkLabel").textContent = names[lastStage];
  $("reviewBack").href = "#" + reviewFrom;
  $("reviewBack").textContent = reviewFrom === "captureTitle" ? "К участку" : "К разбору";
  $("homeLink").hidden = screen !== "work";
  $("workLink").hidden = !(visitedEditor || card.version || card.change || card.photo);
  if (screen === "archive") $("archiveLink").setAttribute("aria-current", "page");
  else $("archiveLink").removeAttribute("aria-current");
  $("status").hidden = screen === "home";
  const heading = stage ? stage.heading : screen === "archive" ? "archiveTitle" : "welcomeTitle";
  document.title = screen === "home" ? "EcoArch Assistant" : `${$(heading).textContent.trim()} · EcoArch`;
  if (moveFocus) {
    $(heading).focus({ preventScroll: true });
    // Keep the navigation above the panel in view, including on small screens.
    window.scrollTo(0, 0);
  }
}

function goToStage(route, moveFocus = true) {
  routeRevision++;
  queuedVisit = null;
  $("loadingCard").hidden = true;
  if (route === "manualReview" && (visibleRoute === "work" || visibleRoute === "captureTitle" || visibleRoute === "analysisTitle")) {
    reviewFrom = visibleRoute === "analysisTitle" ? "analysisTitle" : "captureTitle";
  }
  const hash = "#" + route;
  if (location.hash !== hash || history.state?.ecoarch?.id !== card.id) history.pushState(routeState(), "", hash);
  showScreen(moveFocus);
  rememberEntry();
}

document.addEventListener("click", (event) => {
  if (event.defaultPrevented || event.button !== 0 || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
  const link = event.target.closest('a[href^="#"]');
  const route = link?.hash.slice(1);
  if (!routes.has(route)) return;
  event.preventDefault();
  if (!navigating || route === "home" || route === "archive") goToStage(route);
});

function updateWorkflow() {
  const reviewed = selects.filter((select) => options.includes(select.value) && select.value !== options[0]).length;
  const stale = !$("analysisStale").hidden;
  const manualOnly = aiAvailability === "offline" || aiAvailability === "disabled";
  const imageStatus = card.studyExample ? "Учебный пример" : "Фото добавлено";
  $("captureProgress").textContent = card.photo ? imageStatus : "Без фото";
  $("analysisProgress").textContent = busy ? "Готовим ответ"
    : card.photoMessage ? "Нужно другое фото"
    : stale ? "Условия изменены"
    : card.result ? "Разбор готов"
    : aiAvailability === "offline" ? "Нет связи"
    : manualOnly ? "Без ИИ"
    : card.photo ? imageStatus : "Ожидает фото";
  $("reviewProgress").textContent = `${reviewed} из ${categories.length} отмечено`;
  $("reviewCount").textContent = `${reviewed} из ${categories.length}`;
  $("reviewCount").setAttribute("aria-label", `${reviewed} из ${categories.length} пунктов отмечено вручную`);
  $("analyze").classList.toggle("secondary", Boolean(card.result) && !stale);
  if (!busy) $("analyze").textContent = card.result ? (stale ? "Обновить разбор" : "Повторить разбор")
    : card.studyExample ? "Разобрать иллюстрацию" : "Разобрать фото";
  $("reviewNext").classList.toggle("secondary", !manualOnly && (!card.result || stale));
  const showAnalysisLink = Boolean(card.result || (card.photo && !manualOnly));
  $("captureNext").hidden = !showAnalysisLink;
  $("captureNext").textContent = card.result ? "Открыть разбор" : "К разбору";
  $("captureManual").classList.toggle("secondary", showAnalysisLink);
  const canResume = Boolean(card.version || card.change || card.photo);
  $("workLink").hidden = !(visitedEditor || canResume);
  $("startSurvey").textContent = canResume ? "Продолжить обследование" : "Начать обследование";
  const completed = !card.draft && Boolean($("title").value.trim());
  $("workTitle").textContent = $("title").value.trim() || "Карточка участка";
  $("surveyState").textContent = card.conflict ? "Нужна сверка версий" : completed ? "Обследование завершено" : card.version || card.change || card.photo ? "Черновик обследования" : "Новое обследование";
  $("save").textContent = card.draft ? "Завершить обследование" : "Вернуть в черновики";
  $("analysisEmptyHint").textContent = card.photoMessage ? "Разбор не создан. Вы можете заменить фото или перейти к ручной проверке."
    : manualOnly ? "Вы можете перейти к проверке и записать свои наблюдения."
    : card.photo ? "Выберите тему и нажмите «Разобрать фото». Здесь появятся выводы по вашему участку."
    : "Для разбора добавьте фото на шаге «Участок».";
  $("readAnalysis").hidden = !card.result;
}

$("readAnalysis").addEventListener("click", () => {
  $("resultTitle").focus({ preventScroll: true });
  $("resultTitle").scrollIntoView({ block: "start" });
});

function openDatabase(name, storeName) {
  return new Promise((resolve, reject) => {
    const request = indexedDB.open(name, 1);
    request.onupgradeneeded = () => request.result.createObjectStore(storeName, { keyPath: "id" });
    request.onsuccess = () => resolve(request.result);
    request.onerror = () => reject(request.error);
    request.onblocked = () => reject(new Error("Хранилище браузера занято."));
  });
}

const draftsDatabase = openDatabase("ecoarch-pending", "drafts").catch(() => null);

async function storage(database, storeName, mode, operate) {
  const db = await database;
  if (!db) throw new Error("Хранилище браузера недоступно.");
  return new Promise((resolve, reject) => {
    const transaction = db.transaction(storeName, mode);
    const request = operate(transaction.objectStore(storeName));
    transaction.oncomplete = () => resolve(request.result);
    transaction.onabort = () => reject(transaction.error);
  });
}

function draftStorage(mode, operate) {
  return storage(draftsDatabase, "drafts", mode, operate);
}

function uniqueId() {
  return globalThis.crypto?.randomUUID?.() ?? `${Date.now()}-${Math.random().toString(36).slice(2)}`;
}

function newDraftId() {
  return `local:${uniqueId()}`;
}

function lockDraft(id) {
  if (!navigator.locks?.request) return Promise.resolve(null);
  if (!draftLocks.has(id)) {
    draftLocks.set(id, new Promise((resolve) => {
      navigator.locks.request(`ecoarch-draft:${id}`, { ifAvailable: true }, (lock) => {
        resolve(Boolean(lock));
        // Keep this working copy exclusive until the document is closed.
        if (lock) return new Promise(() => {});
      }).catch(() => resolve(null));
    }));
  }
  return draftLocks.get(id);
}

function storedDraft(value) {
  if (value?.schema === 2 && typeof value.id === "string" && value.record?.id) {
    return { id: value.id, schema: 2, record: value.record, conflict: Boolean(value.conflict) };
  }
  // Old versions stored SurveyRecord directly under the remote survey ID.
  if (typeof value?.id === "string") {
    return { id: value.id, schema: 1, record: value, conflict: false };
  }
  return null;
}

function refreshPending() {
  if (!pendingRequest) pendingRequest = readPending().finally(() => {
    pendingRequest = null;
    renderRecords();
  });
  return pendingRequest;
}

async function readPending() {
  const changes = pendingChanges;
  try {
    const drafts = await draftStorage("readonly", (store) => store.getAll());
    if (changes !== pendingChanges) return;
    const memoryOnly = [...pending.values()].filter((draft) => draft.memoryOnly);
    pending.clear();
    for (const value of drafts) {
      const draft = storedDraft(value);
      if (draft) pending.set(draft.id, draft);
    }
    for (const draft of memoryOnly) pending.set(draft.id, draft);
  } catch {}
}

async function openPending(draft, mayOpen = () => true) {
  const ownKey = draft.schema === 2 && await lockDraft(draft.id);
  if (!mayOpen()) return;
  // A duplicate tab must fork, and legacy drafts remain available for recovery.
  const localId = ownKey ? draft.id : newDraftId();
  openRecord(draft.record, { ...draft, id: localId, memoryOnly: !ownKey || draft.memoryOnly });
  await flushCurrent();
}

async function storePending(current, record, change) {
  const draft = { id: current.localId, schema: 2, record, conflict: current.conflict };
  pendingChanges++;
  pending.set(draft.id, { ...draft, memoryOnly: true });
  try {
    await draftStorage("readwrite", (store) => store.put(draft));
    pendingChanges++;
    pending.set(draft.id, draft);
    current.local = change;
  } catch {}
}

function responseError(status, isJson = false) {
  return Object.assign(new Error(), { status, isJson });
}

function requireResponse(response, expectedType) {
  const type = (response.headers.get("Content-Type") || "").split(";")[0].trim().toLowerCase();
  if (!response.ok) throw responseError(response.status, type === "application/json");
  if (type !== expectedType) throw responseError(502);
}

function friendlyMessage(error, fallback, invalidInput = fallback) {
  if (error.name === "AbortError" || error.status === 504 || error.status === 408) {
    return "Не удалось дождаться ответа. Попробуйте ещё раз через минуту.";
  }
  if (error instanceof TypeError) return "Не удалось связаться с сайтом. Проверьте подключение и попробуйте ещё раз.";
  if (error.status === 401 || error.status === 403) return "Откройте сайт по ссылке для входа и повторите действие.";
  if (error.status === 429) return "Сейчас много запросов. Подождите немного и попробуйте ещё раз.";
  if (error.status === 422 && error.isJson) return invalidInput;
  return fallback;
}

async function requestJson(path, options = {}, timeoutMs = 8000) {
  const controller = new AbortController();
  const timeout = window.setTimeout(() => controller.abort(), timeoutMs);
  try {
    const response = await fetch(path, { cache: "no-store", signal: controller.signal, ...options });
    if (path === "/api/analyze" && response.status === 422 && response.headers.get("Content-Type")?.includes("application/json")) {
      const detail = (await response.json().catch(() => null))?.detail;
      const error = responseError(422, true);
      if (detail?.code === "photo_unsuitable" && ["not_photo", "not_site", "unclear"].includes(detail.reason)
          && typeof detail.message === "string" && detail.message.length <= 320) error.photoMessage = detail.message;
      throw error;
    }
    requireResponse(response, "application/json");
    try {
      const data = await response.json();
      if (data && typeof data === "object" && !Array.isArray(data)) return data;
    } catch (error) {
      if (!(error instanceof SyntaxError)) throw error;
    }
    throw responseError(502);
  } finally {
    window.clearTimeout(timeout);
  }
}

async function requestAnswer(path, payload) {
  const data = await requestJson(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  }, path === "/api/analyze" ? 190_000 : 155_000);
  if (typeof data.text !== "string" || !data.text.trim()) throw responseError(502);
  return data;
}

function surveyPath(id) {
  return `/api/surveys/${encodeURIComponent(id)}`;
}

function sendSurvey(path, method, record) {
  return requestJson(path, {
    method,
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(record),
  });
}

function newCard(record = {}, localDraft = null) {
  return {
    id: record.id ?? uniqueId(),
    localId: localDraft?.id ?? newDraftId(),
    version: record.version ?? 0,
    draft: record.draft ?? true,
    photo: record.photo ?? null,
    studyExample: null,
    checkingExample: false,
    history: copyHistory(record.history ?? []),
    result: record.result ?? "",
    change: 0,
    saved: 0,
    local: 0,
    conflict: Boolean(localDraft?.conflict),
    retry: false,
    capacity: false,
  };
}

function updateAnalyze() {
  const full = card.capacity || card.history.length >= maxAnalyses;
  $("continueSurvey").hidden = !full;
  $("capacityStatus").hidden = !full;
  document.querySelector(".analysis").setAttribute("aria-busy", String(busy));
  document.querySelector(".assistant").setAttribute("aria-busy", String(busy));
  $("report").setAttribute("aria-busy", String(reporting));
  $("analyze").disabled = aiAvailability !== "ready" || !card.photo || card.checkingExample || busy || navigating || full || Boolean(card.photoMessage);
  $("replaceRejected").hidden = !card.photoMessage;
  $("analyze").hidden = $("aiState").hidden = Boolean(card.photoMessage);
  $("report").disabled = busy || navigating || reporting;
  updateFollowup();
  $("aiState").textContent = {
    checking: "Проверяем подключение к ИИ…",
    disabled: "Сейчас ИИ не подключён. Вы можете проверить участок вручную и скачать отчёт.",
    offline: "Пока не удаётся связаться с сайтом. Можно продолжить проверку вручную.",
    ready: card.studyExample ? "ИИ разберёт рисунок как учебный пример благоустройства."
      : card.photo ? "На разбор будут отправлены фото и описание участка." : "Добавьте фото участка, чтобы начать разбор.",
  }[aiAvailability];
  updateWorkflow();
}

function updateStale() {
  const latest = card.history.at(-1);
  const current = readFields();
  $("analysisStale").hidden = !latest || (
    latest.photo === card.photo && contextFields.every((field) => latest[field] === current[field])
  );
  updateFollowup();
  updateWorkflow();
}

function copyHistory(history) {
  return history.map((entry) => ({
    ...entry,
    model: entry.model || legacyPhotoModel,
    editorModel: entry.editorModel || "",
    followups: (entry.followups ?? []).map((reply) => ({
      ...reply, model: reply.model || legacyTextModel, editorModel: reply.editorModel || "",
    })),
  }));
}

function updateFollowup() {
  const latest = card.history.at(-1);
  const stale = !$("analysisStale").hidden;
  const full = (latest?.followups?.length ?? 0) >= 30;
  $("followupPanel").hidden = !latest;
  $("followupSummary").textContent = latest?.followups?.length
    ? `Уточнения к разбору (${latest.followups.length})` : "Уточнить по разбору";
  const canAsk = latest && !card.photoMessage && !stale && !full && !busy && !navigating;
  $("sendFollowup").disabled = aiAvailability !== "ready" || !canAsk;
  $("followupQuestion").disabled = !canAsk;
  $("followupHint").textContent = card.photoMessage ? "Для нового вопроса замените фото и получите разбор."
    : stale
    ? "Обновите разбор после изменения фото или условий, чтобы задать уточняющий вопрос."
    : full ? "В этом разборе сохранено 30 уточнений. Новый разбор начнёт отдельную историю."
    : "Ответ опирается на текст разбора и условия участка. Новые детали проверяйте по новому снимку.";
}

function appendFollowups(target, followups) {
  for (const reply of followups ?? []) {
    const item = document.createElement("div");
    item.className = "followup-entry";
    const question = document.createElement("p");
    const questionText = document.createElement("strong");
    questionText.textContent = reply.question;
    question.append(questionText);
    const answer = document.createElement("p");
    answer.textContent = readableAnswer(reply.text);
    item.append(question, answer);
    target.append(item);
  }
}

function readableAnswer(text) {
  return String(text ?? "")
    .normalize("NFC")
    .replace(/<think>[\s\S]*?<\/think>/gi, "")
    .replace(/<\|[^<>]{1,80}\|>/g, "")
    .replace(/[\u0000-\u0008\u000B\u000C\u000E-\u001F\u007F]/g, "")
    .replace(/^\s*```[a-zA-Z]*\s*$/gm, "")
    .replace(/^\s{0,3}#{1,6}\s+/gm, "")
    .replace(/\*\*([^*\n]+)\*\*/g, "$1")
    .replace(/^\s*[-*]\s+/gm, "• ")
    .trim();
}

function renderAnswer(target, text) {
  const headings = new Set(["Что видно", "Проблемы и потенциал", "Предложения", "Что проверить на месте", "Что проверить"]);
  target.replaceChildren();
  let section = target;
  for (const block of readableAnswer(text).split(/\n{2,}/)) {
    const [first, ...rest] = block.split("\n");
    const name = first.trim().replace(/[:.]$/, "");
    let body = block;
    if (headings.has(name)) {
      section = document.createElement("section");
      section.className = "analysis-section";
      const heading = document.createElement("h3");
      heading.textContent = name;
      section.append(heading, document.createTextNode("\n"));
      target.append(section);
      body = rest.join("\n");
    }
    if (body) {
      const paragraph = document.createElement("p");
      paragraph.textContent = body;
      section.append(paragraph, document.createTextNode("\n\n"));
    }
  }
}

function paintHistory() {
  renderAnswer($("result"), card.result);
  $("result").hidden = !card.result;
  $("history").hidden = card.history.length < 2;
  $("historyTitle").textContent = `Предыдущие разборы (${Math.max(0, card.history.length - 1)})`;
  $("historyEntries").replaceChildren();
  $("followupEntries").replaceChildren();
  appendFollowups($("followupEntries"), card.history.at(-1)?.followups);
  for (const entry of card.history.slice(0, -1).reverse()) {
    const item = document.createElement("details");
    item.className = "history-entry";
    const name = document.createElement("summary");
    name.textContent = [formatDate(entry.savedAt), entry.question || "Общий разбор"].filter(Boolean).join(" · ");
    const description = document.createElement("p");
    description.className = "muted";
    description.textContent = [entry.title, entry.city, entry.sun, entry.details].filter(Boolean).join(" · ");
    const analysis = document.createElement("div");
    renderAnswer(analysis, entry.text);
    item.append(name, description);
    if (entry.photo) {
      const image = document.createElement("img");
      image.src = entry.photo;
      image.alt = "Фото из сохранённого разбора";
      image.loading = "lazy";
      item.append(image);
    }
    item.append(analysis);
    appendFollowups(item, entry.followups);
    $("historyEntries").append(item);
  }
  updateStale();
}

function paintPhoto() {
  $("photo").hidden = !card.photo || Boolean(stream);
  $("empty").hidden = Boolean(card.photo || stream);
  $("studyCaption").hidden = !card.studyExample || Boolean(stream);
  $("sourceTitle").textContent = card.studyExample ? "Учебная иллюстрация для разбора" : "Фото для разбора";
  $("photo").alt = $("analysisPhoto").alt = card.studyExample ? "Учебная иллюстрация двора со скамейкой" : "Фото обследуемого участка";
  $("uploadCaption").textContent = card.photo ? "Заменить фото" : "Добавить фото";
}

function stopCamera() {
  cameraGeneration++;
  for (const track of stream?.getTracks() ?? []) track.stop();
  stream = null;
  $("video").srcObject = null;
  $("video").hidden = true;
  $("take").hidden = true;
  $("take").disabled = true;
  $("camera").hidden = false;
  $("closeCamera").hidden = true;
  paintPhoto();
}

function showPhoto() {
  stopCamera();
  for (const id of ["photo", "analysisPhoto"]) {
    if (card.photo) $(id).src = card.photo;
    else $(id).removeAttribute("src");
  }
  $("analysisSource").hidden = !card.photo;
  paintPhoto();
  updateAnalyze();
}

async function fetchSample(path) {
  const response = await fetch(path);
  requireResponse(response, "image/jpeg");
  return response.blob();
}

// Shared cards and backups store the image itself. Match it in full, even on HTTP phones.
async function restoreStudyExample(current) {
  const photo = current.photo;
  if (photo?.length !== benchDataLength) return;
  current.checkingExample = true;
  try {
    benchReference ??= fetchSample(photoSamples.bench.path).then(readPhoto).catch(error => {
      benchReference = null;
      throw error;
    });
    if (photo === await benchReference && current.photo === photo) current.studyExample = "bench";
  } catch {
    // A missing reference must never opt a photograph into the illustration workflow.
  } finally {
    if (card === current && current.photo === photo) {
      current.checkingExample = false;
      paintPhoto();
      updateAnalyze();
    }
  }
}

async function setPhoto(blob, generation, sampleKey = "") {
  const photo = await readPhoto(blob);
  if (generation !== imageGeneration) return false;
  const studyExample = sampleKey === "bench" ? "bench" : null;
  if (studyExample) benchReference = Promise.resolve(photo);
  if (photo === card.photo) {
    card.studyExample = studyExample;
    card.checkingExample = false;
    showPhoto();
    return true;
  }
  if (encodedSize({ ...snapshot(card), photo }) > maxRecordBytes - recordReserveBytes) {
    card.capacity = true;
    updateAnalyze();
    photoNotice("В карточке мало места для нового фото. Продолжите в новой карточке. Текущее фото сохранено.", true);
    return false;
  }
  if (card.photo) {
    const title = $("title").value.trim();
    const accepted = await window.EcoArchConfirm({
      title: "Заменить фото участка?",
      message: (title ? `Вы меняете снимок в карточке «${title}».` : "В этой карточке уже есть снимок.")
        + (sampleKey ? " Данные примера заполнят свободные поля и заменят подсказки прежнего примера. Ваши записи и отметки сохранятся."
          : " Описание и отметки проверки сохранятся.")
        + (card.result ? " Прежний разбор останется привязан к старому фото." : ""),
      confirmLabel: "Заменить фото", cancelLabel: "Оставить прежнее",
    });
    if (!accepted || generation !== imageGeneration) return false;
  }
  card.photo = photo;
  card.studyExample = studyExample;
  card.checkingExample = false;
  card.photoMessage = "";
  analysisNotice("");
  card.capacity = false;
  showPhoto();
  updateStale();
  markChanged();
  return true;
}

function encodePhoto(source, width, height) {
  const ratio = Math.min(1, 1600 / Math.max(width, height));
  const canvas = document.createElement("canvas");
  canvas.width = Math.max(1, Math.round(width * ratio));
  canvas.height = Math.max(1, Math.round(height * ratio));
  const context = canvas.getContext("2d");
  context.fillStyle = "#fff";
  context.fillRect(0, 0, canvas.width, canvas.height);
  context.drawImage(source, 0, 0, canvas.width, canvas.height);
  return new Promise((resolve, reject) => canvas.toBlob(
    (blob) => blob ? resolve(blob) : reject(new Error("Не удалось обработать изображение.")), "image/jpeg", 0.86
  ));
}

async function openCamera() {
  if (!navigator.mediaDevices?.getUserMedia) {
    $("nativeCamera").click();
    return;
  }
  const generation = ++cameraGeneration;
  $("camera").hidden = true;
  $("closeCamera").hidden = false;
  photoNotice("Разрешите доступ к камере.");
  try {
    const candidate = await navigator.mediaDevices.getUserMedia({ audio: false, video: { facingMode: { ideal: "environment" } } });
    if (generation !== cameraGeneration) {
      candidate.getTracks().forEach((track) => track.stop());
      return;
    }
    stream = candidate;
    $("video").hidden = false;
    $("video").srcObject = stream;
    $("take").hidden = false;
    paintPhoto();
    photoNotice("Камера открыта.");
  } catch {
    if (generation !== cameraGeneration) return;
    stopCamera();
    photoNotice("Камера недоступна. Проверьте разрешения или загрузите снимок.", true);
  }
}

$("video").addEventListener("loadeddata", () => {
  $("take").disabled = !stream || !$("video").videoWidth;
});
$("camera").addEventListener("click", openCamera);
$("closeCamera").addEventListener("click", () => {
  imageGeneration++;
  stopCamera();
  photoNotice("Камера закрыта.");
});
$("take").addEventListener("click", async () => {
  const video = $("video");
  const generation = ++imageGeneration;
  $("take").disabled = true;
  try {
    const blob = await encodePhoto(video, video.videoWidth, video.videoHeight);
    if (!await setPhoto(blob, generation)) return;
    photoNotice("Снимок готов. Теперь можно разобрать фото.");
  } catch {
    if (generation !== imageGeneration) return;
    photoNotice("Не удалось сделать снимок. Попробуйте ещё раз.", true);
  } finally {
    if (generation === imageGeneration && stream) $("take").disabled = !video.videoWidth;
  }
});

async function loadFile(event) {
  const file = event.target.files[0];
  event.target.value = "";
  if (!file) return;
  const generation = ++imageGeneration;
  if (file.size > 30 * 1024 * 1024) {
    photoNotice("Выберите фото размером до 30 МБ.", true);
    return;
  }
  const url = URL.createObjectURL(file);
  try {
    const image = new Image();
    image.src = url;
    await image.decode();
    const blob = await encodePhoto(image, image.naturalWidth, image.naturalHeight);
    if (!await setPhoto(blob, generation)) return;
    photoNotice("Фото добавлено.");
  } catch {
    if (generation !== imageGeneration) return;
    if (!/\.hei[cf]$/i.test(file.name) && !/^image\/hei[cf]/i.test(file.type)) {
      photoNotice("Браузер не прочитал этот формат. Сохраните фото как JPEG, PNG или WebP либо сделайте новый снимок.", true);
      return;
    }
    photoNotice("Преобразуем HEIC/HEIF в JPEG…");
    try {
      const response = await fetch("/api/convert-heic", { method: "POST", body: file });
      requireResponse(response, "image/jpeg");
      const jpeg = await response.blob();
      if (!await setPhoto(jpeg, generation)) return;
      photoNotice("Фото добавлено.");
    } catch (error) {
      if (generation === imageGeneration) {
        photoNotice(friendlyMessage(error, "Не удалось открыть это фото. Выберите снимок в формате JPEG или PNG."), true);
      }
    }
  } finally {
    URL.revokeObjectURL(url);
  }
}

$("file").addEventListener("change", loadFile);
$("nativeCamera").addEventListener("change", loadFile);
window.addEventListener("pagehide", stopCamera);

$("city").addEventListener("input", () => { cityEdited = true; });

async function chooseSample(event) {
  const button = event.currentTarget;
  const sample = photoSamples[button.dataset.sample];
  const generation = ++imageGeneration;
  button.disabled = true;
  try {
    if (!await setPhoto(await fetchSample(sample.path), generation, button.dataset.sample)) return;
    const prior = Object.values(photoSamples).find((item) => item.title === $("title").value || item.details === $("details").value);
    let changed = false;
    for (const field of ["title", "city", "details"]) {
      const value = $(field).value;
      const previousExample = prior && value === prior[field] && (field !== "city" || !cityEdited);
      const defaultCity = field === "city" && !cityEdited && value === "Алматы";
      const available = !value.trim() && (field !== "city" || !cityEdited);
      if (value !== sample[field] && (available || previousExample || defaultCity)) {
        $(field).value = sample[field];
        changed = true;
      }
    }
    photoNotice(card.studyExample ? `Выбрана учебная иллюстрация «${sample.title}».` : `Выбрано фото «${sample.title}».`);
    clearTitleHint();
    updateStale();
    if (changed) markChanged();
  } catch {
    if (generation === imageGeneration) photoNotice("Не удалось загрузить пример. Попробуйте ещё раз.", true);
  } finally {
    button.disabled = false;
  }
}
document.querySelectorAll("[data-sample]").forEach((button) => button.addEventListener("click", chooseSample));

function readFields() {
  return Object.fromEntries(fields.map((field) => [field, $(field).value.trim()]));
}

function invalidate() {
  updateStale();
  markChanged();
}

for (const field of contextFields) {
  $(field).addEventListener("input", invalidate);
}
$("notes").addEventListener("input", markChanged);
for (const select of selects) select.addEventListener("change", markChanged);

function syncTopic(showCustom = false) {
  const question = $("question").value.trim();
  const matchingTopic = Object.keys(topicQuestions).find((topic) => topicQuestions[topic] === question);
  $("topic").value = matchingTopic ?? "custom";
  if (showCustom) $("customQuestion").open = !matchingTopic;
}

$("question").addEventListener("input", () => {
  customQuestionDraft = $("question").value;
  syncTopic();
});
$("topic").addEventListener("change", () => {
  const topic = $("topic").value;
  if (topic === "custom") {
    const previous = $("question").value;
    $("question").value = customQuestionDraft;
    $("customQuestion").open = true;
    $("question").focus();
    if (previous !== customQuestionDraft) invalidate();
    return;
  }
  $("question").value = topicQuestions[topic];
  $("customQuestion").open = false;
  invalidate();
});

function readPhoto(blob) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(reader.result);
    reader.onerror = () => reject(reader.error);
    reader.readAsDataURL(blob);
  });
}

$("analyze").addEventListener("click", async () => {
  if (!card.photo || card.photoMessage || card.checkingExample || busy || aiAvailability !== "ready" || navigating) return;
  const nextEntry = { ...readFields(), photo: card.photo, text: "", followups: [] };
  if (card.history.length >= maxAnalyses ||
      encodedSize({ ...snapshot(card), history: [...card.history, nextEntry] }) + 100_000 > maxRecordBytes - recordReserveBytes) {
    card.capacity = true;
    updateAnalyze();
    analysisNotice("Чтобы сохранить всю историю, продолжите обследование в новой карточке.", true);
    return;
  }
  const current = card;
  const { notes, ...context } = readFields();
  const photo = card.photo;
  const model = activeModels.photo;
  busy = true;
  updateAnalyze();
  $("analyze").textContent = "Анализируем…";
  analysisNotice(card.studyExample ? "ИИ готовит учебный разбор иллюстрации." : "Проверяем снимок. Если участок хорошо виден, ИИ подготовит разбор.");
  try {
    const payload = { ...context, photo: photo.split(",")[1] };
    if (card.studyExample) payload.studyExample = card.studyExample;
    const data = await requestAnswer("/api/analyze", payload);
    if (current !== card) return;
    card.history = [...card.history, {
      ...context, photo, text: data.text, savedAt: Date.now(), model: data.model || model,
      editorModel: data.editorModel || "", followups: [],
    }];
    card.result = data.text;
    $("followupQuestion").value = "";
    followupNotice("");
    paintHistory();
    markChanged();
    analysisNotice("Разбор готов. Проверьте выводы.");
  } catch (error) {
    if (current !== card || card.photo !== photo) return;
    if (error.photoMessage) {
      card.photoMessage = error.photoMessage;
      analysisNotice(error.photoMessage, true);
    } else analysisNotice(error.status === 413
      ? "Фото слишком большое для разбора. Выберите снимок поменьше."
      : friendlyMessage(error, "Сейчас не удалось разобрать фото. Попробуйте ещё раз чуть позже.",
        "Проверьте фото и описание участка, затем повторите разбор."), true);
  } finally {
    busy = false;
    $("analyze").textContent = "Разобрать фото";
    updateAnalyze();
    applyQueuedVisit();
  }
});

$("followupForm").addEventListener("submit", async (event) => {
  event.preventDefault();
  const current = card;
  const analysis = current.history.at(-1);
  const question = $("followupQuestion").value.trim();
  if (aiAvailability !== "ready" || busy || navigating || card.photoMessage || !analysis || !$("analysisStale").hidden) return;
  if (!question) {
    followupNotice("Напишите вопрос об участке. Например, как улучшить подход к скамейке?", true);
    $("followupQuestion").focus();
    return;
  }
  const replies = analysis.followups ?? [];
  if (replies.length >= 30) return;
  const context = Object.fromEntries(contextFields.map((field) => [field, analysis[field] ?? ""]));
  const model = activeModels.text;
  const payload = { analysis: { ...context, text: analysis.text, followups: replies }, question };
  if (encodedSize(payload) > 150_000) {
    followupNotice("Переписка достигла лимита. Повторите разбор фото, чтобы начать новое обсуждение.", true);
    return;
  }
  if (encodedSize(snapshot(card)) + 100_000 > maxRecordBytes - 65_536) {
    card.capacity = true;
    updateAnalyze();
    followupNotice("В карточке мало места. Продолжите обследование в новой карточке, сохранив прежнюю историю.", true);
    return;
  }
  busy = true;
  updateAnalyze();
  $("sendFollowup").textContent = "Отвечаем…";
  followupNotice("Текстовый ассистент готовит ответ…");
  try {
    const data = await requestAnswer("/api/followup", payload);
    if (card !== current || card.history.at(-1) !== analysis) return;
    const reply = {
      question, text: data.text, model: data.model || model,
      editorModel: data.editorModel || "", savedAt: Date.now(),
    };
    card.history = [...card.history.slice(0, -1), { ...analysis, followups: [...replies, reply] }];
    $("followupQuestion").value = "";
    paintHistory();
    markChanged();
    followupNotice("Ответ готов и добавлен к истории этого разбора.");
  } catch (error) {
    followupNotice(error.status === 413
      ? "В этой переписке уже много текста. Начните новый разбор, чтобы задать вопрос."
      : friendlyMessage(error, "Сейчас не удалось получить ответ. Попробуйте отправить вопрос ещё раз чуть позже.",
        "Уточните вопрос об этом участке. Например, как улучшить подход к скамейке?"), true);
  } finally {
    busy = false;
    $("sendFollowup").textContent = "Спросить";
    updateAnalyze();
    applyQueuedVisit();
  }
});

function formatDate(value) {
  return new Date(value).toLocaleString("ru-RU", { dateStyle: "medium", timeStyle: "short" });
}

function rememberCard(id, localId) {
  try {
    if (id) sessionStorage.setItem("ecoarch-card", id);
    else sessionStorage.removeItem("ecoarch-card");
    if (id && localId) sessionStorage.setItem("ecoarch-draft", localId);
    else sessionStorage.removeItem("ecoarch-draft");
  } catch {}
}

function rememberedCard() {
  try {
    return sessionStorage.getItem("ecoarch-card");
  } catch {
    return null;
  }
}

function rememberedDraft() {
  try {
    return sessionStorage.getItem("ecoarch-draft");
  } catch {
    return null;
  }
}

function openRecord(record = {}, localDraft = null, previousLocalId = null) {
  imageGeneration++;
  card = newCard(record, localDraft);
  restoreStudyExample(card);
  cityEdited = Boolean(record.city) && !Object.values(photoSamples).some((s) => s.city === record.city
    && (s.title === record.title || s.details === record.details));
  if (previousLocalId && !localDraft) card.localId = previousLocalId;
  showPhoto();
  photoNotice("");
  analysisNotice("");
  followupNotice("");
  $("followupQuestion").value = "";
  for (const field of fields) $(field).value = record[field] ?? (field === "city" ? "Алматы" : "");
  clearTitleHint();
  if (!record.sun) $("sun").selectedIndex = 0;
  syncTopic(true);
  customQuestionDraft = $("topic").value === "custom" ? $("question").value : "";
  selects.forEach((select, index) => { select.value = record.checks?.[index] ?? options[0]; });
  $("history").open = false;
  $("followupPanel").open = false;
  $("analysisSource").open = false;
  notify("", false, "reportStatus");
  $("saveAsCopy").hidden = !card.conflict;
  paintHistory();
  if (localDraft) {
    card.change = 1;
    card.local = localDraft.memoryOnly ? 0 : 1;
    saveNotice(card.conflict
      ? "Карточку изменили на другом устройстве. Сохраните свою правку отдельной копией."
      : "Изменения ожидают отправки.", card.conflict);
  } else {
    saveNotice(record.id ? savedMessage(card) : "");
  }
  rememberCard(record.id, card.localId);
}

function clearDeletedCard() {
  lastStage = "captureTitle";
  reviewFrom = "analysisTitle";
  visitedEditor = false;
  openRecord();
  showScreen(false);
  rememberEntry();
}

function savedMessage(current) {
  return current.draft ? "Черновик сохранён в журнале." : "Обследование сохранено в журнале.";
}

function markChanged() {
  card.change++;
  if (history.state?.ecoarch?.id === card.id && history.state.ecoarch.empty) rememberEntry();
  rememberCard(card.id, card.localId);
  saveNotice("Есть изменения…");
  scheduleSave();
}

function scheduleSave() {
  window.clearTimeout(saveTimer);
  saveTimer = window.setTimeout(flushCurrent, 600);
}

function snapshot(current) {
  const values = readFields();
  return {
    ...values,
    id: current.id,
    version: current.version,
    draft: current.draft || !values.title,
    photo: current.photo,
    result: current.result,
    history: copyHistory(current.history),
    checks: selects.map((select) => select.value),
    savedAt: Date.now(),
  };
}

async function dropPending(localId) {
  if (!localId) return;
  pendingChanges++;
  pending.delete(localId);
  await draftStorage("readwrite", (store) => store.delete(localId)).catch(() => {});
}

function sameSurvey(left, right) {
  const sameFields = [...fields, "draft", "photo", "result"].every((key) => left[key] === right[key]);
  return sameFields &&
    JSON.stringify(left.checks) === JSON.stringify(right.checks) &&
    left.history.length === right.history.length &&
    left.history.every((entry, index) => {
      const other = right.history[index];
      const replies = entry.followups ?? [];
      const otherReplies = other.followups ?? [];
      return [...contextFields, "photo", "text", "savedAt"].every((key) => entry[key] === other[key]) &&
        (entry.model || legacyPhotoModel) === (other.model || legacyPhotoModel) &&
        (entry.editorModel || "") === (other.editorModel || "") &&
        replies.length === otherReplies.length &&
        replies.every((reply, replyIndex) => {
          const otherReply = otherReplies[replyIndex];
          return ["question", "text", "savedAt"].every((key) => reply[key] === otherReply[key]) &&
            (reply.model || legacyTextModel) === (otherReply.model || legacyTextModel) &&
            (reply.editorModel || "") === (otherReply.editorModel || "");
        });
    });
}

async function writeSurvey(record) {
  const path = surveyPath(record.id);
  try {
    const saved = await sendSurvey(path, "PUT", record);
    if (saved.id !== record.id || !Number.isInteger(saved.version) || saved.version <= record.version) {
      throw responseError(502);
    }
    return saved;
  } catch (error) {
    if (error.status === 409) {
      const latest = await requestJson(path).catch(() => null);
      if (latest && sameSurvey(latest, record)) return latest;
    }
    throw error;
  }
}

async function persist(current, record, change) {
  // New keys are unique even when Web Locks are unavailable. Locks let a reload
  // safely reuse its own key while a duplicate tab creates another working copy.
  while (navigator.locks?.request && await lockDraft(current.localId) === false) {
    const previousLocalId = current.localId;
    current.localId = newDraftId();
    if (current === card) {
      rememberCard(current.id, current.localId);
      if (history.state?.ecoarch?.localId === previousLocalId) rememberEntry();
    }
  }
  await storePending(current, record, change);

  if (current.conflict) {
    saveNotice("Карточку изменили на другом устройстве. Сохраните свою правку отдельной копией.", true);
    renderRecords();
    return;
  }

  try {
    const saved = await writeSurvey(record);
    current.version = saved.version;
    current.saved = change;
    current.retry = false;
    await dropPending(current.localId);
    if (current.change === change) saveNotice(savedMessage(saved));
    const summary = { id: saved.id, title: saved.title, city: saved.city, savedAt: saved.savedAt, version: saved.version, draft: saved.draft };
    listChanges++;
    recordList = [summary, ...recordList.filter((item) => item.id !== saved.id)];
  } catch (error) {
    current.retry = !error.status || error.status === 429 || error.status >= 500;
    if (error.status === 409) {
      current.conflict = true;
      await storePending(current, record, change);
      $("saveAsCopy").hidden = false;
      saveNotice("Карточку изменили на другом устройстве. Сохраните свою правку отдельной копией.", true);
    } else if (error.status) {
      if (error.status === 413) {
        current.capacity = true;
        if (current === card) updateAnalyze();
      }
      const message = error.status === 413
        ? "Для продолжения откройте новую карточку."
        : friendlyMessage(error, "Пока не удалось сохранить карточку в общем журнале.",
          "Проверьте поля карточки и попробуйте сохранить её снова.");
      saveNotice(current.local === change ? `Сохранено в браузере. ${message}` : message, true);
    } else {
      saveNotice(current.local === change
        ? "Нет связи с сервером. Изменения сохранены в этом браузере."
        : "Не удалось сохранить. Оставьте карточку открытой и повторите попытку.", true);
    }
  }
  renderRecords();
}

async function flushCurrent() {
  window.clearTimeout(saveTimer);
  const current = card;
  while (saving) await saving;
  if (card !== current || current.change === current.saved) return true;
  const change = current.change;
  saveNotice("Сохраняем…");
  saving = persist(current, snapshot(current), change);
  try {
    await saving;
  } finally {
    saving = null;
    if (current === card && current.change !== change) scheduleSave();
  }
  return current.change === current.saved || current.change === current.local;
}

let journalLoaded = false;
let journalUnavailable = false;

function renderRecords() {
  const records = recordList.map((record) => ({ ...record, localId: null }));
  for (const [localId, localDraft] of pending) {
    const record = localDraft.record;
    records.push({
      id: record.id, title: record.title, city: record.city, savedAt: record.savedAt,
      version: record.version, draft: record.draft, localId, conflict: localDraft.conflict,
    });
  }
  records.sort((a, b) => b.savedAt - a.savedAt);
  const query = $("recordSearch").value.trim();
  const filter = $("recordFilter").value;
  const words = normalizeSearch(query).split(/\s+/).filter(Boolean);
  const visible = records.filter((record) => {
    const draft = record.draft || record.localId || record.conflict;
    if ((filter === "draft" && !draft) || (filter === "complete" && draft)) return false;
    const text = normalizeSearch(`${record.title ?? ""} ${record.city ?? ""}`);
    return words.every((word) => text.includes(word));
  });
  const list = $("records");
  const signature = JSON.stringify([records, query, filter, journalLoaded, journalUnavailable]);
  if (list.dataset.signature === signature) return;
  const active = document.activeElement;
  const focusedKey = active?.closest(".record")?.dataset.key;
  const focusedAction = active?.dataset.action;
  const openKey = list.querySelector('[aria-expanded="true"]')?.closest(".record")?.dataset.key;
  list.dataset.signature = signature;
  list.replaceChildren();
  const filtered = Boolean(query || filter !== "all");
  $("recordCount").textContent = filtered ? `Показано ${visible.length} из ${records.length}`
    : records.length || journalLoaded ? `Всего записей: ${records.length}`
    : journalUnavailable ? "" : "Загружаем записи…";
  $("clearRecordFilters").hidden = !filtered;
  const hiddenLocal = records.filter((record) => record.localId && !visible.includes(record)).length;
  $("localFilterHint").hidden = !hiddenLocal;
  $("localFilterHint").textContent = hiddenLocal ? `Локальных правок вне результатов: ${hiddenLocal}. Сбросьте фильтры, чтобы открыть их.` : "";
  if (!visible.length) {
    const empty = document.createElement("p");
    empty.className = "muted record-empty";
    empty.textContent = records.length ? "По этим условиям записей нет. Измените поиск или сбросьте фильтры."
      : journalLoaded && !journalUnavailable ? "Пока нет обследований. Нажмите «Новая карточка», чтобы добавить первый участок." : "";
    if (empty.textContent) list.append(empty);
    if (focusedKey) $("fresh").focus({ preventScroll: true });
    return;
  }

  let nextFocus = null;
  for (const record of visible) {
    const row = document.createElement("article");
    row.className = "record";
    row.dataset.key = record.localId ? `local:${record.localId}` : `shared:${record.id}`;
    const name = document.createElement("span");
    name.className = "record-info";
    const title = document.createElement("strong");
    title.textContent = record.title || "Карточка без названия";
    const state = record.conflict ? "conflict" : record.localId ? "local" : record.draft ? "draft" : "complete";
    const badge = document.createElement("span");
    badge.className = "record-state";
    badge.dataset.state = state;
    badge.textContent = { conflict: "Нужна сверка", local: "Локальная правка", draft: "Черновик", complete: "Завершено" }[state];
    const heading = document.createElement("span");
    heading.className = "record-heading";
    heading.append(title, badge);
    const date = document.createElement("span");
    date.className = "muted";
    date.textContent = [
      record.localId ? "На этом устройстве" : "",
      record.conflict ? "Конфликт версий" : "",
      record.city,
      formatDate(record.savedAt),
    ].filter(Boolean).join(" · ");
    name.append(heading, date);

    const open = document.createElement("button");
    open.type = "button";
    open.className = "record-open";
    open.dataset.action = "open";
    open.setAttribute("aria-label", `Открыть: ${title.textContent}. ${badge.textContent}. ${date.textContent}`);
    const arrow = document.createElement("span");
    arrow.className = "record-arrow";
    arrow.setAttribute("aria-hidden", "true");
    open.append(name, arrow);
    open.addEventListener("click", () => navigate(async (stillHere) => {
      $("loadingCard").hidden = false;
      const local = record.localId && pending.get(record.localId);
      if (record.localId) {
        if (!local) throw new Error("Локальная правка уже сохранена или удалена. Обновите журнал.");
        await openPending(local, stillHere);
      } else {
        const saved = await requestJson(surveyPath(record.id));
        if (!stillHere()) return;
        openRecord(saved);
      }
      if (!stillHere()) return;
      notify("Карточка открыта.");
      return "captureTitle";
    }));

    const tools = document.createElement("div");
    tools.className = "record-options";
    tools.id = `record-tools-${row.dataset.key}`;
    tools.hidden = row.dataset.key !== openKey;
    const more = document.createElement("button");
    more.type = "button";
    more.className = "record-more secondary";
    more.dataset.action = "more";
    more.textContent = "Ещё";
    more.setAttribute("aria-label", `Ещё действия: ${title.textContent}`);
    more.setAttribute("aria-controls", tools.id);
    more.setAttribute("aria-expanded", String(!tools.hidden));
    more.addEventListener("click", () => {
      const expanded = !tools.hidden;
      const previous = list.querySelector('[aria-expanded="true"]');
      if (previous) {
        $(previous.getAttribute("aria-controls")).hidden = true;
        previous.setAttribute("aria-expanded", "false");
      }
      tools.hidden = expanded;
      more.setAttribute("aria-expanded", String(!expanded));
    });
    const remove = document.createElement("button");
    remove.type = "button";
    remove.className = "secondary delete-record";
    remove.dataset.action = "delete";
    remove.textContent = record.localId ? "Удалить локальную правку" : "Удалить из журнала";
    remove.addEventListener("click", async () => {
      const approved = await window.EcoArchConfirm({
        title: record.localId ? "Удалить правку с устройства?" : "Удалить карточку для всей команды?",
        message: record.localId
          ? `Вы удаляете правку «${title.textContent}» из этого браузера. Восстановить несохранённые изменения из общего журнала не получится.`
          : `Карточка «${title.textContent}» исчезнет из общего журнала вместе с её фото и разборами. Для восстановления понадобится скачанная копия.`,
        confirmLabel: "Удалить", cancelLabel: "Отмена", danger: true,
      });
      if (!approved) return;
      await navigate(async () => {
        if (record.localId) {
          if (!await discardLocalRecord(record)) {
            journalNotice("Правка уже изменилась или сохранилась. Проверьте запись в журнале.");
            return;
          }
          if (card.localId === record.localId) clearDeletedCard();
        } else {
          await requestJson(`${surveyPath(record.id)}?version=${record.version}`, { method: "DELETE" });
          listChanges++;
          recordList = recordList.filter((item) => item.id !== record.id);
          if (card.id === record.id && !pending.has(card.localId)) clearDeletedCard();
        }
        renderRecords();
        journalNotice(record.localId ? "Локальная правка удалена." : "Карточка удалена из общего журнала.");
      }, record.localId);
    });
    tools.append(remove);
    row.append(open, more, tools);
    list.append(row);
    if (row.dataset.key === focusedKey) {
      nextFocus = focusedAction === "delete" && !tools.hidden ? remove : focusedAction === "more" ? more : open;
    }
  }
  if (focusedKey) (nextFocus || list.querySelector(".record-open")).focus({ preventScroll: true });
}

function normalizeSearch(text) {
  return String(text).normalize("NFKC").toLocaleLowerCase("ru-RU").replaceAll("ё", "е");
}

// Check the on-disk revision in the same IndexedDB transaction that removes it.
async function discardLocalRecord(summary) {
  const local = pending.get(summary.localId);
  const matches = (draft) => draft?.record.savedAt === summary.savedAt && draft.record.version === summary.version;
  if (!matches(local)) return false;
  let removed = false;
  if (await draftsDatabase) {
    await draftStorage("readwrite", (store) => {
      const read = store.get(summary.localId);
      read.onsuccess = () => {
        const stored = storedDraft(read.result);
        if (matches(stored)) {
          store.delete(summary.localId);
          removed = true;
        } else if (!stored && local.memoryOnly) {
          removed = true;
        }
      };
      return read;
    });
  } else {
    removed = Boolean(local.memoryOnly);
  }
  if (!removed) return false;
  pendingChanges++;
  pending.delete(summary.localId);
  return true;
}

$("recordSearch").addEventListener("input", renderRecords);
$("recordFilter").addEventListener("change", renderRecords);
$("clearRecordFilters").addEventListener("click", () => {
  $("recordSearch").value = "";
  $("recordFilter").value = "all";
  renderRecords();
  $("recordSearch").focus({ preventScroll: true });
});

async function refreshRecords() {
  if (listRequest) return;
  listRequest = true;
  const changes = listChanges;
  try {
    const { records } = await requestJson("/api/surveys");
    if (!Array.isArray(records)) throw responseError(502);
    if (changes === listChanges) recordList = records;
    journalLoaded = true;
    journalUnavailable = false;
    notify("", false, "journalConnection");
  } catch {
    journalUnavailable = true;
    notify("Нет связи с общим журналом. Записи обновятся, когда сервер снова будет доступен.", true, "journalConnection");
  } finally {
    listRequest = false;
    await refreshPending();
  }
}

function lockNavigation(locked) {
  navigating = locked;
  workspace.inert = locked;
  workspace.setAttribute("aria-busy", String(locked));
  if (!locked) $("loadingCard").hidden = true;
  $("save").disabled = $("fresh").disabled = locked;
  updateAnalyze();
}

async function navigate(action, discardLocalId = null) {
  if (busy || navigating) {
    if (busy) {
      const notice = $("archive").hidden ? analysisNotice : journalNotice;
      notice("Дождитесь завершения разбора, чтобы открыть другую карточку.");
    }
    return;
  }
  const revision = ++routeRevision;
  const stillHere = () => revision === routeRevision;
  imageGeneration++;
  lockNavigation(true);
  let focusTarget = null;
  try {
    if (discardLocalId && saving) await saving;
    const pendingDiscard = discardLocalId && card.localId === discardLocalId && pending.get(discardLocalId);
    if (pendingDiscard && (card.change === card.local || sameSurvey(snapshot(card), pendingDiscard.record))) {
      window.clearTimeout(saveTimer);
      if (stillHere()) focusTarget = await action(stillHere);
    } else if (await flushCurrent()) {
      if (stillHere()) focusTarget = await action(stillHere);
    } else if (stillHere()) notify("Сохраните текущие изменения перед переходом.", true);
  } catch (error) {
    const message = error.status === 404 ? "Карточки уже нет в журнале. Выберите другую запись."
      : error.status === 409 ? "Карточка изменилась. Откройте её повторно, чтобы увидеть последние правки."
      : friendlyMessage(error, "Не удалось выполнить действие в журнале. Попробуйте ещё раз.");
    if (stillHere()) journalNotice(message, true);
  } finally {
    lockNavigation(false);
    if (focusTarget && stillHere()) {
      goToStage(typeof focusTarget === "string" ? focusTarget : "captureTitle");
    }
    applyQueuedVisit();
  }
}

function clearTitleHint() {
  $("title").removeAttribute("aria-invalid");
  notify("", false, "titleHint");
}

function hasSiteTitle() {
  if ($("title").value.trim()) return true;
  if ($("capturePanel").hidden) goToStage("captureTitle", false);
  $("title").setAttribute("aria-invalid", "true");
  notify("Введите название, например «Двор у школы».", true, "titleHint");
  $("title").focus();
  return false;
}

$("title").addEventListener("input", () => {
  if ($("title").value.trim()) clearTitleHint();
});

async function saveRecord() {
  if ($("save").disabled || !hasSiteTitle()) return;
  const current = card;
  const reopen = !current.draft;
  $("save").disabled = true;
  try {
    const noObservations = selects.every((select) => select.value === options[0]) && !$("notes").value.trim();
    if (reopen || noObservations) {
      const accepted = await window.EcoArchConfirm(reopen ? {
        title: "Вернуть обследование в черновики?",
        message: "В журнале изменится статус этой карточки. Все материалы сохранятся.",
        confirmLabel: "Вернуть в черновики", cancelLabel: "Оставить завершённым",
      } : {
        title: "Завершить без полевых отметок?",
        message: "Все пять пунктов пока останутся со статусом «Не проверено». Вы сможете дополнить карточку позже.",
        confirmLabel: "Завершить", cancelLabel: "Продолжить проверку",
      });
      if (!accepted || card !== current || $("work").hidden || $("reviewPanel").hidden) return;
    }
    current.draft = reopen;
    markChanged();
    await flushCurrent();
    if (card === current) notify($("saveState").textContent, $("saveState").hasAttribute("data-error"), "reportStatus");
  } finally {
    $("save").disabled = navigating;
  }
}

$("saveAsCopy").addEventListener("click", async () => {
  if (saving || navigating) return;
  if (busy) {
    saveNotice("Дождитесь завершения разбора, чтобы сохранить отдельную копию.");
    return;
  }
  const previousLocalId = card.localId;
  const record = snapshot(card);
  delete record.id;
  record.version = 0;
  openRecord(record);
  goToStage("captureTitle");
  markChanged();
  if (await flushCurrent()) {
    await dropPending(previousLocalId);
    renderRecords();
  }
});

$("context").addEventListener("submit", (event) => {
  event.preventDefault();
});
$("save").addEventListener("click", saveRecord);

function downloadFile(blob, name) {
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = name;
  document.body.append(link);
  link.click();
  link.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 30_000);
}

$("report").addEventListener("click", async () => {
  if (reporting || busy || navigating) return;
  if (!hasSiteTitle()) return;
  const current = card;
  const record = snapshot(current);
  reporting = true;
  updateAnalyze();
  $("report").textContent = "Готовим PDF…";
  notify("", false, "reportStatus");
  const controller = new AbortController();
  const timeout = window.setTimeout(() => controller.abort(), 30_000);
  try {
    const response = await fetch("/api/report", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(record),
      signal: controller.signal,
    });
    requireResponse(response, "application/pdf");
    const file = await response.blob();
    if (await file.slice(0, 5).text() !== "%PDF-") throw responseError(502);
    const title = record.title.replace(/[<>:"/\\|?*\u0000-\u001F]/g, "").slice(0, 80).trim();
    downloadFile(file, `EcoArch-${title || "отчёт"}.pdf`);
    if (card === current) notify("PDF подготовлен. Файл доступен в загрузках браузера.", false, "reportStatus");
  } catch (error) {
    if (card === current) notify(friendlyMessage(error, "Не удалось скачать отчёт. Попробуйте ещё раз.",
      "Проверьте фото и поля карточки, затем снова нажмите «Скачать PDF»."), true, "reportStatus");
  } finally {
    window.clearTimeout(timeout);
    reporting = false;
    $("report").textContent = "Скачать PDF";
    updateAnalyze();
  }
});
$("fresh").addEventListener("click", () => navigate(async () => {
  openRecord();
  notify("Открыта новая карточка.");
  return "captureTitle";
}));
$("continueSurvey").addEventListener("click", () => navigate(async () => {
  const record = snapshot(card);
  if (record.title) record.title = `${record.title.slice(0, 105)} · продолжение`;
  delete record.id;
  record.version = 0;
  record.draft = true;
  record.result = "";
  record.history = [];
  openRecord(record);
  markChanged();
  await flushCurrent();
  notify("Продолжение открыто в новой карточке с теми же условиями. Прежние разборы остались в исходной карточке журнала.");
  return true;
}));

async function refreshAiStatus() {
  if (statusRequest) return;
  statusRequest = true;
  try {
    const data = await requestJson("/api/status");
    if (typeof data.enabled !== "boolean") throw responseError(502);
    aiAvailability = data.enabled ? "ready" : "disabled";
    activeModels = {
      photo: data.models?.photo || data.model || activeModels.photo,
      text: data.models?.text || data.model || activeModels.text,
    };
    updateAnalyze();
    if (card.retry && !saving && !navigating) await flushCurrent();
  } catch {
    aiAvailability = "offline";
    updateAnalyze();
  } finally {
    statusRequest = false;
  }
}

async function normalizeImport(record) {
  const photo = record.photo instanceof Blob ? await readPhoto(record.photo) : record.photo ?? null;
  const values = Object.fromEntries(fields.map((name) => [name, record[name] ?? ""]));
  const { notes, ...context } = values;
  const savedAt = record.savedAt ?? Date.now();
  return {
    ...values,
    id: record.id,
    version: 0,
    draft: Boolean(record.draft) || !values.title,
    photo,
    result: record.result ?? "",
    history: copyHistory(record.history ?? (record.result ? [{ ...context, photo, text: record.result, savedAt }] : [])),
    checks: record.checks ?? categories.map(() => options[0]),
    savedAt,
  };
}

let importing = false;

$("backup").addEventListener("click", async (event) => {
  event.preventDefault();
  const button = event.currentTarget;
  if (button.getAttribute("aria-busy") === "true") return;
  button.setAttribute("aria-busy", "true");
  journalNotice("Готовим файл с обследованиями…");
  try {
    const response = await fetch("/api/surveys/backup", { cache: "no-store" });
    requireResponse(response, "application/json");
    const file = await response.blob();
    if (!(await file.slice(0, 128).text()).trimStart().startsWith("{")) throw responseError(502);
    downloadFile(file, "ecoarch-backup.json");
    journalNotice("Файл с обследованиями готов. Его можно найти в загрузках браузера.");
  } catch (error) {
    journalNotice(friendlyMessage(error, "Не удалось скачать сохранение. Попробуйте ещё раз."), true);
  } finally {
    button.removeAttribute("aria-busy");
  }
});

async function importRecords(records, source) {
  if (importing) return;
  if (!records.length) {
    journalNotice("В сохранении нет карточек для восстановления.");
    return;
  }
  importing = true;
  $("importLegacy").disabled = $("restore").disabled = true;
  journalNotice("Проверяем записи в общем журнале…");
  let imported = 0;
  let existing = 0;
  let failed = 0;
  try {
    const journal = await requestJson("/api/surveys");
    if (!Array.isArray(journal.records)) throw responseError(502);
    const presentIds = new Set(journal.records.map((record) => record.id));
    const newIds = new Set();
    for (const record of records) {
      if (!record || typeof record.id !== "string" || !record.id.trim()) failed++;
      else if (presentIds.has(record.id)) existing++;
      else newIds.add(record.id);
    }
    if (!newIds.size) {
      journalNotice(failed ? `В журнале уже есть ${existing}. Записей без номера: ${failed}.` : "Все карточки из сохранения уже есть в журнале.");
      return;
    }
    const approved = await window.EcoArchConfirm({
      title: "Добавить карточки в общий журнал?",
      message: `${source} Новых карточек: ${newIds.size}. Существующие записи сохранятся без изменений.`,
      confirmLabel: "Добавить в журнал", cancelLabel: "Отмена",
    });
    if (!approved) {
      journalNotice("Восстановление отменено.");
      return;
    }
    journalNotice("Добавляем карточки в журнал…");
    for (const record of records) {
      if (!newIds.has(record?.id)) continue;
      try {
        const result = await sendSurvey("/api/surveys/import", "POST", await normalizeImport(record));
        if (typeof result.imported !== "boolean") throw responseError(502);
        if (result.imported) imported++;
        else existing++;
      } catch {
        failed++;
      }
    }
    journalNotice(`Добавлено ${imported}. Уже в журнале ${existing}.${failed ? ` Не удалось перенести ${failed}.` : ""}`, Boolean(failed));
    await refreshRecords();
  } catch (error) {
    journalNotice(friendlyMessage(error, "Не удалось проверить общий журнал. Попробуйте восстановить файл ещё раз."), true);
  } finally {
    importing = false;
    $("importLegacy").disabled = $("restore").disabled = false;
  }
}

const legacyRecords = storage(openDatabase("ecoarch", "surveys"), "surveys", "readonly", (store) => store.getAll()).catch(() => []);
legacyRecords.then((records) => { $("importLegacy").hidden = !records.length; });
$("importLegacy").addEventListener("click", async () => {
  await importRecords(await legacyRecords, "Вы выбрали прежние записи из этого браузера.");
});

$("restore").addEventListener("change", async (event) => {
  const file = event.target.files[0];
  event.target.value = "";
  if (!file) return;
  try {
    if (file.size > 250 * 1024 * 1024) throw new Error();
    const backup = JSON.parse(await file.text());
    if (backup.schema !== 1 || !Array.isArray(backup.records)) throw new Error();
    await importRecords(backup.records, `Выбран файл «${file.name}».`);
  } catch {
    journalNotice("Не удалось открыть файл. Выберите сохранение, которое вы скачали в EcoArch.", true);
  }
});

async function restoreVisitCard(target, stillHere) {
  await refreshPending();
  if (!stillHere()) return;
  const local = pending.get(target.localId || target.id);
  if (local?.record.id === target.id) {
    await openPending(local, stillHere);
    return;
  }
  let record;
  try {
    record = await requestJson(surveyPath(target.id));
  } catch (error) {
    // A newly opened, untouched form has no journal row yet.
    if (error.status !== 404 || !target.empty) throw error;
    if (stillHere()) openRecord();
    return;
  }
  if (stillHere()) openRecord(record, null, target.localId);
}

function requestVisit(initial = false) {
  const entries = history.state?.ecoarch;
  const remembered = initial && rememberedCard();
  if (initial && !entries && !remembered && ["analysisTitle", "manualReview"].includes(currentRoute())) {
    history.replaceState(null, "", "#captureTitle");
  }
  const target = entries ?? (remembered ? { id: remembered, localId: rememberedDraft() } : routeState().ecoarch);
  queuedVisit = { target, initial, revision: ++routeRevision };
  applyQueuedVisit();
}

async function applyQueuedVisit() {
  if (!queuedVisit || navigating) return;
  const { target, initial, revision } = queuedVisit;
  const switchCard = target.id !== card.id || (target.localId && target.localId !== card.localId);
  if (switchCard && busy) {
    notify("Откроем выбранный участок, когда закончится текущий разбор.");
    return;
  }
  queuedVisit = null;
  const stillHere = () => revision === routeRevision;
  const previousRoute = visibleRoute;
  if (switchCard) {
    lockNavigation(true);
    $("loadingCard").hidden = false;
    if (initial) $("home").hidden = true;
  }
  try {
    if (switchCard) {
      if (!await flushCurrent()) {
        if (stillHere()) {
          history.replaceState(routeState(), "", "#" + previousRoute);
          notify("Переход отложен. Сначала сохраните изменения в открытой карточке.", true);
        }
        return;
      }
      if (!stillHere()) return;
      await restoreVisitCard(target, stillHere);
    }
    if (!stillHere()) return;
    lastStage = stages.find((stage) => stage.route === target.lastStage)?.route || "captureTitle";
    reviewFrom = target.reviewFrom === "captureTitle" ? "captureTitle" : "analysisTitle";
    visitedEditor = Boolean(target.visitedEditor);
    if (switchCard) notify("");
    showScreen(!initial);
    rememberEntry();
  } catch (error) {
    if (!stillHere()) return;
    const fallbackRoute = currentRoute() === "home" ? "home" : "archive";
    history.replaceState(routeState(), "", "#" + fallbackRoute);
    if (initial && error.status === 404) rememberCard(null);
    notify("");
    showScreen(!initial);
    if (fallbackRoute === "archive") {
      journalNotice(error.status === 404 ? "Этот участок уже удалён. Выберите другую карточку в журнале."
        : "Не удалось загрузить выбранный участок. Проверьте связь и откройте его из журнала.", true);
    }
  } finally {
    if (switchCard) lockNavigation(false);
    if (queuedVisit) applyQueuedVisit();
  }
}

window.addEventListener("popstate", () => requestVisit());

function refreshFromServer() {
  if (!document.hidden) {
    refreshAiStatus();
    refreshRecords();
  }
}

window.addEventListener("beforeunload", (event) => {
  if (card.change !== card.saved && card.change !== card.local) {
    event.preventDefault();
    event.returnValue = "";
  }
});

document.addEventListener("visibilitychange", () => {
  if (document.hidden && card.change !== card.local && card.change !== card.saved) flushCurrent();
  else refreshFromServer();
});
window.addEventListener("focus", refreshFromServer);
window.addEventListener("online", refreshFromServer);
window.setInterval(refreshFromServer, 5000);
updateAnalyze();
requestVisit(true);
refreshFromServer();
