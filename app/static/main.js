"use strict";
const byId = (id) => document.getElementById(id);
const fmt = new Intl.DateTimeFormat("ru-RU", {
  timeZone: "Europe/Moscow",
  dateStyle: "short",
  timeStyle: "medium",
});
const reasons = {
  UNKNOWN_CARD: "Карта не найдена",
  CARD_INACTIVE: "Карта неактивна",
  BLOCKED: "Действует блокировка",
  GATE_CLOSED: "Турникет на обслуживании",
  LIFT_CLOSED: "Подъёмник закрыт",
  PASS_INACTIVE: "Ски-пасс неактивен",
  OUT_OF_DATE: "Ски-пасс вне срока действия",
  VIP_ONLY: "Вход только для VIP",
  REENTRY: "С последнего прохода прошло меньше 5 минут",
  LIMIT: "Лимит исчерпан",
};
const names = {
  id: "№",
  turnstile_id: "Турникет",
  credential_id: "Карта",
  ski_pass_id: "Ски-пасс",
  uid: "UID",
  decided_at: "Время, МСК",
  status: "Статус",
  reason_code: "Причина",
  ride_day: "Дата",
  document_number: "Номер",
  document_type: "Документ",
  verification_status: "Проверка",
  valid_until: "Действует до",
  customer_id: "Клиент",
  full_name: "Фамилия и имя",
  phone: "Телефон",
  email: "Почта",
  birth_date: "Дата рождения",
  registered_at: "Регистрация",
  name: "Подъёмник",
  serial_number: "Серийный №",
  lane_type: "Вход",
  in_service: "В работе",
  lift_id: "Подъёмник",
  usage_type: "Тариф",
  usage_limit: "Лимит",
  valid_from: "С",
  access_level: "Доступ",
  benefit_document_id: "Документ",
  rides: "Поездки",
  days: "Дни",
  remaining: "Остаток",
  last_ok: "Последний проход",
  credential_uid: "UID",
  issued_at: "Выдана",
  starts_at: "Начало",
  ends_at: "Конец",
  created_by: "Оператор",
  created_at: "Создано",
  reason: "Причина",
  place: "Место",
  change_from_previous_active_day: "Изменение",
  refusals: "Отказы",
  total: "Всего",
  cumulative_pct: "Накоплено, %",
  cards: "Карт",
  active_uid: "Действующий UID",
  latest_issue: "Последняя выдача",
  attempts: "Попытки",
  approved: "Проходы",
  denied: "Отказы",
  visitors_passes: "Ски-пассов",
  refreshed_at: "Обновлено",
};
const translations = {
  APPROVED: "Разрешено",
  DENIED: "Отказ",
  RIDES: "Поездки",
  DAYS: "Дни",
  UNLIMITED: "Безлимит",
  STANDARD: "Обычный",
  ACTIVE: "Активен",
  INACTIVE: "Неактивен",
  REPLACED: "Заменена",
  CANCELLED: "Отменён",
  SUSPENDED: "Приостановлен",
  VERIFIED: "Проверен",
  PENDING: "На проверке",
  REJECTED: "Отклонён",
  STUDENT_ID: "Студенческий",
  PENSION_CERTIFICATE: "Пенсионное",
  DISABILITY_CERTIFICATE: "Справка",
  ...reasons,
};
async function request(path, data) {
  const res = await fetch(
    path,
    data
      ? {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(data),
        }
      : {},
  );
  const json = await res.json();
  if (!res.ok)
    throw new Error(typeof json.detail === "string" ? json.detail : "Проверьте заполнение полей.");
  return json;
}
function showError(e) {
  byId("error").textContent = e.message;
}
function table(container, rows, keys) {
  const dest = byId(container);
  dest.replaceChildren();
  if (!rows.length) {
    dest.textContent = "Записей пока нет";
    return;
  }
  const el = document.createElement("table"),
    head = el.createTHead().insertRow(),
    body = el.createTBody();
  const columns =
    keys || Object.keys(rows[0]).filter((k) => !["device_event_id", "device_time"].includes(k));
  columns.forEach((k) => {
    const th = document.createElement("th");
    th.textContent = names[k] || k;
    head.append(th);
  });
  for (const row of rows) {
    const tr = body.insertRow();
    for (const k of columns) {
      const td = tr.insertCell(),
        v = row[k];
      let label = v ?? "—";
      if (typeof v === "boolean") label = v ? "Да" : "Нет";
      if (typeof v === "string" && /^\d{4}-\d{2}-\d{2}T\d{2}:/.test(v))
        label = fmt.format(new Date(v));
      if (
        [
          "status",
          "usage_type",
          "access_level",
          "lane_type",
          "reason_code",
          "verification_status",
          "document_type",
        ].includes(k)
      )
        label = Object.hasOwn(translations, v) ? translations[v] : label;
      if (k === "status" && ["DENIED", "APPROVED"].includes(v)) {
        const tag = document.createElement("span");
        tag.textContent = label;
        if (v === "DENIED") tag.className = "red";
        td.append(tag);
      } else td.textContent = label;
    }
  }
  dest.append(el);
}
async function recent() {
  const r = await request("/api/events?direction=desc&limit=6");
  table("recent", r.items, ["decided_at", "uid", "turnstile_id", "status", "reason_code"]);
}
let offset = 0,
  reportOffset = 0,
  retryPayload = null;
async function journal() {
  const q = new URLSearchParams({
    q: byId("query").value,
    direction: byId("sort").value,
    offset,
    limit: 15,
  });
  const r = await request("/api/" + byId("entity").value + "?" + q);
  table("items", r.items);
  byId("prev").disabled = !offset;
  byId("next").disabled = !r.more;
  byId("pos").textContent = "Страница " + (offset / 15 + 1);
}
const params = {
  8: ["pass_id", "№ ски-пасса", "1"],
  9: ["gate_id", "№ турникета", "1"],
  10: ["reason", "Код отказа", "VIP_ONLY"],
};
async function analytics() {
  const code = byId("report").value;
  if (!code) return;
  let q = new URLSearchParams({ offset: reportOffset, limit: 15 });
  if (params[code]) q.set(params[code][0], byId("arg").value);
  const r = await request("/api/reports/" + code + "?" + q);
  table("data", r.items);
  byId("rprev").disabled = !reportOffset;
  byId("rnext").disabled = !r.more;
  byId("rpos").textContent = "Страница " + (reportOffset / 15 + 1);
}
const titles = {
  scan: "Контроль прохода",
  desk: "Касса и карты",
  journal: "Журнал и справочники",
  reports: "Отчёты курорта",
};
document.querySelectorAll("[data-tab]").forEach(
  (button) =>
    (button.onclick = () => {
      const tab = button.dataset.tab;
      byId("error").textContent = "";
      byId("page").textContent = titles[tab];
      for (const key of Object.keys(titles)) byId(key).hidden = key !== tab;
      document
        .querySelectorAll("nav button")
        .forEach((b) => b.classList.toggle("selected", b.dataset.tab === tab));
      if (tab === "journal") journal().catch(showError);
      if (tab === "reports") analytics().catch(showError);
      if (tab === "scan") recent().catch(showError);
    }),
);
document
  .querySelectorAll("[data-uid]")
  .forEach((b) => (b.onclick = () => (byId("uid").value = b.dataset.uid)));
// Считыватель запоминает только наличие карты в зоне чтения, а не её права.
let cardPresent = false,
  sending = false;
function readerControls() {
  const locked = cardPresent || sending;
  byId("gate").disabled = locked;
  byId("uid").disabled = locked;
  document.querySelectorAll("[data-uid]").forEach((b) => (b.disabled = locked));
  byId("send").disabled = locked;
  byId("removeCard").disabled = !cardPresent;
  byId("retry").disabled = sending;
  byId("readerState").textContent = cardPresent
    ? "Карта у считывателя. Повторное чтение не выполняется."
    : "Считыватель свободен.";
}
async function send(payload) {
  if (sending) return;
  sending = true;
  readerControls();
  byId("retry").hidden = true;
  byId("resultUid").textContent = payload.uid + "   /   ВХОД " + payload.turnstile_id;
  byId("verdict").textContent = "Проверка…";
  byId("result").className = "box landscape";
  byId("message").textContent = "";
  try {
    const e = await request("/api/scan", payload);
    byId("connection").textContent = "Сервер подключён";
    byId("connection").className = "up";
    const ok = e.status === "APPROVED";
    byId("result").classList.add(ok ? "yes" : "no");
    byId("verdict").textContent = ok ? "Проход разрешён" : "Вход закрыт";
    byId("message").textContent =
      (ok ? "Проход учтён" : reasons[e.reason_code]) + " · запись № " + e.id;
    retryPayload = null;
    recent().catch(showError);
  } catch (e) {
    byId("connection").textContent = "Ошибка запроса";
    byId("connection").className = "";
    byId("verdict").textContent = "Вход закрыт";
    byId("message").textContent = "Решение не получено. " + e.message;
    retryPayload = payload;
    byId("retry").hidden = false;
  } finally {
    sending = false;
    readerControls();
  }
}
// Повтор сетевой отправки использует прежний UUID, а не новое считывание.
byId("retry").onclick = () => retryPayload && send(retryPayload);
// Удаление карты из зоны чтения не вызывает обращения к серверу.
byId("removeCard").onclick = () => {
  cardPresent = false;
  readerControls();
};
byId("swipe").onsubmit = (e) => {
  e.preventDefault();
  if (cardPresent || sending) return;
  const uid = byId("uid").value.trim().toUpperCase(),
    turnstile_id = Number(byId("gate").value);
  const payload = {
    uid,
    turnstile_id,
    device_event_id: crypto.randomUUID(),
    device_time: new Date().toISOString(),
  };
  cardPresent = true;
  retryPayload = null;
  readerControls();
  send(payload);
};
readerControls();
function form(id, run) {
  const f = byId(id);
  f.onsubmit = async (e) => {
    e.preventDefault();
    const button = f.querySelector("button"),
      out = f.querySelector("output");
    button.disabled = true;
    out.className = "";
    out.textContent = "";
    const obj = Object.fromEntries(new FormData(f).entries());
    for (const key in obj) if (!obj[key]) obj[key] = null;
    try {
      out.textContent = await run(obj);
    } catch (e) {
      out.textContent = e.message;
      out.className = "bad";
    } finally {
      button.disabled = false;
    }
  };
}
form("customer", async (data) => {
  const item = await request("/api/customers", data);
  byId("issue").elements.customer_id.value = item.id;
  return "Гость зарегистрирован. Номер " + item.id;
});
form("issue", async (data) => {
  const item = await request("/api/passes", data);
  byId("replace").elements.pass_id.value = item.pass_id;
  byId("replace").elements.old_uid.value = data.uid;
  if (!cardPresent && !sending) byId("uid").value = data.uid;
  return "Ски-пасс № " + item.pass_id + " и карта № " + item.card_id + " выданы";
});
form("replace", async ({ pass_id, old_uid, new_uid }) => {
  const r = await request("/api/passes/" + pass_id + "/replace", { old_uid, new_uid });
  if (!cardPresent && !sending) byId("uid").value = new_uid;
  return "Выдана новая карта № " + r.card_id;
});
form("block", async ({ target, target_id, reason, created_by }) => {
  if (
    !confirm(
      "Подтвердите блокировку объекта № " +
        target_id +
        ". Блокировка карты и ски-пасса постоянная.",
    )
  )
    return "Операция отменена";
  const item = await request("/api/blocks", { [target]: target_id, reason, created_by });
  return "Блокировка № " + item.id + " установлена";
});
byId("usage").onchange = () => (byId("quota").disabled = byId("usage").value === "UNLIMITED");
byId("search").onclick =
  byId("entity").onchange =
  byId("sort").onchange =
    () => {
      offset = 0;
      journal().catch(showError);
    };
byId("query").onkeydown = (event) => {
  if (event.key === "Enter") byId("search").click();
};
byId("prev").onclick = () => {
  offset = Math.max(0, offset - 15);
  journal().catch(showError);
};
byId("next").onclick = () => {
  offset += 15;
  journal().catch(showError);
};
byId("report").onchange = () => {
  const arg = params[byId("report").value];
  byId("arglabel").hidden = !arg;
  if (arg) {
    byId("argname").textContent = arg[1];
    byId("arg").value = arg[2];
  }
  byId("build").click();
};
byId("build").onclick = () => {
  reportOffset = 0;
  analytics().catch(showError);
};
byId("rprev").onclick = () => {
  reportOffset = Math.max(0, reportOffset - 15);
  analytics().catch(showError);
};
byId("rnext").onclick = () => {
  reportOffset += 15;
  analytics().catch(showError);
};
async function init() {
  const today = new Date(Date.now() + 3 * 3600000).toISOString().slice(0, 10);
  byId("from").value = today;
  byId("until").value = Number(today.slice(0, 4)) + (today.slice(5, 7) > "04" ? 1 : 0) + "-04-30";
  const [lifts, gates, reports] = await Promise.all([
    request("/api/lifts?limit=200"),
    request("/api/gates?limit=200"),
    request("/api/reports"),
  ]);
  for (const t of gates.items) {
    const lift = lifts.items.find((l) => l.id === t.lift_id);
    byId("gate").add(
      new Option(
        t.id +
          " · " +
          (lift?.name || t.serial_number) +
          " / " +
          (t.lane_type === "VIP" ? "VIP" : "обычный"),
        t.id,
      ),
    );
  }
  for (const r of reports) byId("report").add(new Option(r.id + ". " + r.title, r.id));
  byId("connection").textContent = "Сервер подключён";
  byId("connection").className = "up";
  await recent();
}
init().catch((e) => {
  byId("connection").textContent = "Нет связи";
  showError(e);
});
