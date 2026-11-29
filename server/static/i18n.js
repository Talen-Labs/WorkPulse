(function () {
  const key = "workpulse.ui-language";
  const saved = localStorage.getItem(key);
  const language = saved === "en" || saved === "zh-CN"
    ? saved
    : (/^en\b/i.test(navigator.language) ? "en" : "zh-CN");

  function t(zh, en) {
    return language === "en" ? en : zh;
  }

  const statuses = {
    active: ["Collecting", "Device check-in and permissions are working."],
    paused: ["Paused", "The member paused collection."],
    outside_work_hours: ["Outside work hours", "Collection is paused outside the configured work hours."],
    permission_missing: ["Missing permissions", "Required permissions are missing."],
    offline: ["Offline", "The device has stopped checking in."],
  };
  const permissions = {
    "窗口文字权限": "Accessibility",
    "屏幕录制权限": "Screen Recording",
  };
  const errors = {
    "请先登录管理员账号": "Sign in as administrator first.",
    "开源单管理员版仅允许初始化 1 个管理员账号": "Only one administrator can be set up.",
    "用户名至少 2 位，密码至少 6 位": "Use at least 2 characters for the username and 6 for the password.",
    "用户名或密码错误": "Incorrect username or password.",
    "缺少访问凭证": "The access token is missing.",
    "链接无效或已过期": "The link is invalid or expired.",
    "当天日报尚未生成，请稍后再试": "The report has not been generated yet. Try again later.",
    "员工不存在": "Member not found.",
    "请填写员工姓名": "Enter the member’s name.",
    "请先填写 API 地址（Base URL）和 API Key": "Enter the API base URL and API key first.",
    "没有可更新的字段": "No changes to save.",
    not_found: "Not found.",
  };

  function statusText(status) {
    if (status.code === "never_seen") {
      return status.label === "已绑定待心跳"
        ? ["Awaiting first check-in", "The device is linked but has yet to check in."]
        : ["Not enrolled", "The device has not been enrolled."];
    }
    return statuses[status.code] || [];
  }

  function complianceLabel(status = {}) {
    return t(status.label || "", statusText(status)[0] || status.label || "");
  }

  function complianceHint(status = {}) {
    if (language !== "en") return status.hint || "";
    if (status.code === "permission_missing" && status.missing_permissions?.length) {
      return "Missing: " + status.missing_permissions.map((name) => permissions[name] || name).join(", ");
    }
    if (status.code === "offline" && status.heartbeat_age_seconds != null) {
      return `Last check-in was ${Math.floor(status.heartbeat_age_seconds / 60)} min ago.`;
    }
    return statusText(status)[1] || status.hint || "";
  }

  function errorMessage(message) {
    return t(message, errors[message] || message);
  }

  document.documentElement.lang = language;
  if (language === "en") {
    document.querySelectorAll("[data-en]").forEach((node) => { node.textContent = node.dataset.en; });
    document.querySelectorAll("[data-en-placeholder]").forEach((node) => { node.placeholder = node.dataset.enPlaceholder; });
  }

  document.querySelectorAll("[data-language]").forEach((select) => {
    select.value = language;
    select.addEventListener("change", () => {
      if (!document.dispatchEvent(new Event("workpulse-language-change", { cancelable: true }))) {
        select.value = language;
        return;
      }
      localStorage.setItem(key, select.value);
      location.reload();
    });
  });

  window.WorkPulseI18n = { language, t, complianceLabel, complianceHint, errorMessage };
})();
