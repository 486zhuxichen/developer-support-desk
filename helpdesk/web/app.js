const form = document.querySelector("#create-ticket");
const list = document.querySelector("#tickets");
const queueMessage = document.querySelector("#queue-message");
const formMessage = document.querySelector("#form-message");
const refreshButton = document.querySelector("#refresh");
const submitButton = document.querySelector("#submit-ticket");
const template = document.querySelector("#ticket-template");
let queueRequest = 0;

function showMessage(element, text, error = false) {
  element.textContent = text;
  element.classList.toggle("error", error);
}

async function request(url, method = "GET", body) {
  const options = { method };
  if (body !== undefined) {
    options.headers = { "Content-Type": "application/json" };
    options.body = JSON.stringify(body);
  }
  let response;
  try {
    response = await fetch(url, options);
  } catch {
    throw new Error("无法连接到工单服务，请检查服务是否正在运行。");
  }
  const data = await response.json();
  if (!response.ok) {
    throw new Error(data.error || `请求失败（${response.status}）`);
  }
  return data;
}

function attachRecommendation(item, ticketId) {
  const details = item.querySelector(".ticket-recommendation");
  const attempted = details.querySelector(".recommendation-attempted");
  const message = details.querySelector(".recommendation-message");
  const step = details.querySelector(".recommendation-step");
  let loading = false;

  details.addEventListener("toggle", async () => {
    if (!details.open || loading) return;
    loading = true;
    attempted.hidden = true;
    step.hidden = true;
    showMessage(message, "正在查找适用的排障步骤…");
    try {
      const advice = await request(`/api/tickets/${ticketId}/recommendation`);
      const titles = advice.attempted.map(check => check.title);
      if (titles.length) {
        attempted.textContent = `已识别到你尝试过${titles.join("、")}。`;
        attempted.hidden = false;
      }
      const next = advice.next_step;
      if (next) {
        step.querySelector("h4").textContent = next.title;
        step.querySelector(".recommendation-reason").textContent = next.reason;
        step.querySelector(".recommendation-instruction").textContent = next.instruction;
        step.querySelector("a").href = next.source_url;
        step.hidden = false;
      }
      showMessage(message, advice.message);
    } catch (error) {
      showMessage(message, error.message, true);
    } finally {
      loading = false;
    }
  });
}

function renderTicket(ticket) {
  const item = template.content.firstElementChild.cloneNode(true);
  item.querySelector(".ticket-id").textContent = `#${ticket.id}`;
  item.querySelector(".ticket-title").textContent = ticket.title;
  item.querySelector(".description").textContent = ticket.description;
  const attempts = item.querySelector(".attempts");
  if (ticket.attempts) {
    attempts.hidden = false;
    attempts.querySelector("p").textContent = ticket.attempts;
  }
  const select = item.querySelector(".ticket-status");
  const message = item.querySelector(".ticket-message");
  select.value = ticket.status;
  select.dataset.status = ticket.status;
  select.setAttribute("aria-label", `工单 #${ticket.id} 的状态`);
  select.addEventListener("change", async () => {
    select.disabled = true;
    showMessage(message, "正在更新…");
    try {
      const saved = await request(`/api/tickets/${ticket.id}`, "PATCH", { status: select.value });
      ticket.status = saved.status;
      select.dataset.status = saved.status;
      showMessage(message, "状态已保存。");
    } catch (error) {
      select.value = ticket.status;
      showMessage(message, error.message, true);
    } finally {
      select.disabled = false;
    }
  });
  attachRecommendation(item, ticket.id);
  return item;
}

async function loadTickets() {
  const current = ++queueRequest;
  refreshButton.disabled = true;
  try {
    const { tickets } = await request("/api/tickets");
    if (current !== queueRequest) return;
    list.replaceChildren(...tickets.map(renderTicket));
    showMessage(queueMessage, tickets.length ? `共 ${tickets.length} 张工单` : "还没有工单。可以先试着创建一张示例工单。");
  } catch (error) {
    if (current === queueRequest) showMessage(queueMessage, error.message, true);
  } finally {
    if (current === queueRequest) refreshButton.disabled = false;
  }
}

refreshButton.addEventListener("click", loadTickets);
document.querySelector("#fill-example").addEventListener("click", () => {
  const { title, description, attempts } = form.elements;
  if ([title, description, attempts].some(field => field.value.trim()) && !confirm("用示例替换当前表单内容？")) return;
  title.value = "VS Code 1.120 更新后终端无法启动";
  description.value = "Windows 上的 VS Code 更新到 1.120 后，PowerShell、CMD 和 Git Bash 都在启动时退出。编辑器提示无法启动 ConPTY，Windows 同时报告找不到 pcwutl.dll。";
  attempts.value = "切换 PowerShell 和 CMD、分别启用和关闭 VS Code 自带的 ConPTY 库、以管理员运行 VS Code，均未恢复。系统文件检查未报告完整性问题，尝试注册 DLL 时提示无法加载该模块。";
  title.focus();
});

form.addEventListener("submit", async event => {
  event.preventDefault();
  const data = Object.fromEntries(new FormData(form));
  submitButton.disabled = true;
  showMessage(formMessage, "正在保存…");
  try {
    const { id } = await request("/api/tickets", "POST", data);
    form.reset();
    showMessage(formMessage, `已创建工单 #${id}。`);
    await loadTickets();
  } catch (error) {
    showMessage(formMessage, error.message, true);
  } finally {
    submitButton.disabled = false;
  }
});

loadTickets();
