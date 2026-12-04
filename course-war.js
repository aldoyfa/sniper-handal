const { chromium } = require("playwright");

const PROFILE_DIR = "./six-profile";
const RETRY_INTERVAL_MS = 500;
const TOO_MANY_REQUESTS_RETRY_MS = 30000;

const PLAN_URL =
  "https://six.itb.ac.id/app/mahasiswa:18223113+2026-1/registrasi/rencanastudi/2021048539";
const TARGETS = [
  {
    courseCode: "DK3014",
    label: "DK3014 / class 02",
    noticeIndex: 1,
    url: "https://six.itb.ac.id/app/mahasiswa:18223113+2026-1/registrasI/mk/2021048539/kelas/50713?fakultas=FSRD&prodi=174#50713",
    addSuccessPattern: /berhasil ditambahkan/i,
  },
];

let context;
let planPage;
let editablePlan = false;

(async () => {
  context = await chromium.launchPersistentContext(PROFILE_DIR, {
    headless: false,
    viewport: null,
  });
  planPage = context.pages()[0] || (await context.newPage());
  for (const target of TARGETS) {
    target.page = await context.newPage();
  }

  await Promise.all([
    planPage.goto(PLAN_URL, { waitUntil: "domcontentloaded" }),
    ...TARGETS.map((target) => target.page.goto(target.url, { waitUntil: "domcontentloaded" })),
  ]);

  console.log("\n==========================================");
  console.log(" SIX COURSE WAR");
  console.log("==========================================\n");
  console.log(`This will poll every ${RETRY_INTERVAL_MS / 1000} seconds. The first available target wins:`);
  console.log("Batal Kirim → Ambil → Kirim.\n");
  console.log("Starting seat watch now.\n");

  while (true) {
    const pollStartedAt = Date.now();
    let target;
    try {
      target = await getFirstAvailableTarget();
    } catch (error) {
      if (error.code !== "TOO_MANY_REQUESTS") {
        throw error;
      }

      const now = new Date().toLocaleTimeString("id-ID");
      console.log(
        `[${now}] Too Many Requests. Retrying in ${TOO_MANY_REQUESTS_RETRY_MS / 1000}s...`,
      );
      await planPage.waitForTimeout(TOO_MANY_REQUESTS_RETRY_MS);
      continue;
    }

    const now = new Date().toLocaleTimeString("id-ID");

    if (!target) {
      console.log(
        `[${now}] All target classes are full. Retrying in ${RETRY_INTERVAL_MS / 1000}s...`,
      );
      const remainingWaitMs = Math.max(0, RETRY_INTERVAL_MS - (Date.now() - pollStartedAt));
      await planPage.waitForTimeout(remainingWaitMs);
      continue;
    }

    console.log(
      `[${now}] ${target.label} seat found (${target.available} available). Starting registration...`,
    );
    await registerTarget(target);
    console.log(`\n✅ ${target.label} was added and the KRS was submitted successfully.`);
    break;
  }

  await context.close();
})().catch(async (error) => {
  console.error(`\n❌ ${error.message}`);

  if (editablePlan) {
    try {
      await resubmitCurrentPlan();
      console.log("✅ Safety re-submit completed.");
    } catch (resubmitError) {
      console.error(`❌ Safety re-submit failed: ${resubmitError.message}`);
    }
  }

  console.log("Browser remains open for manual review. Press Enter to close it.");
  await waitForEnter();
  await context?.close();
  process.exitCode = 1;
});

async function getFirstAvailableTarget() {
  const capacities = await Promise.all(TARGETS.map(async (target) => {
    const response = await target.page.reload({ waitUntil: "domcontentloaded" });
    const pageText = await target.page.locator("body").innerText().catch(() => "");
    if (response?.status() === 429 || /too many requests/i.test(pageText)) {
      const error = new Error("Too Many Requests");
      error.code = "TOO_MANY_REQUESTS";
      throw error;
    }

    const capacity = await target.page.evaluate((noticeIndex) => {
      const elements = document.querySelectorAll(".list-group-item.notice");
      if (noticeIndex >= elements.length) {
        throw new Error(
          `Target class element #${noticeIndex + 1} was not found; ` +
          `the page only contains ${elements.length} class element(s).`,
        );
      }

      const element = elements[noticeIndex];
      if (!element) {
        return null;
      }

      const text = element.innerText;
      const pageText = document.body.innerText;
      const quota = Number((text.match(/Kuota\s*(\d+)/i) || [])[1]);
      const applicants = Number((text.match(/Pendaftar\s*(\d+)/i) || [])[1]);
      const buttonId = element.querySelector('button[type="submit"]')?.id;
      const courseCode = (pageText.match(/\b[A-Z]{2}\d{4}\b/) || [])[0] || null;

      return { quota, applicants, available: quota - applicants, buttonId, courseCode };
    }, target.noticeIndex ?? 0);

    if (!capacity) {
      return { ...target, available: 0, buttonId: null };
    }

    if (!Number.isFinite(capacity.available) || !capacity.buttonId) {
      throw new Error(`Could not read ${target.courseCode} capacity or its Ambil button.`);
    }

    const courseCode = target.courseCode || capacity.courseCode;
    if (!courseCode) {
      throw new Error(`Could not read the course code for ${target.label}.`);
    }

    return {
      ...target,
      ...capacity,
      courseCode,
      label: target.courseCode ? target.label : `${courseCode} / ${target.label}`,
    };
  }));

  return capacities.find((target) => target.available > 0) || null;
}

async function registerTarget(target) {
  const startedAt = Date.now();
  const krsForm = getKrsForm(planPage);

  if (await krsForm.locator("#form_withdraw").isVisible().catch(() => false)) {
    await submitAndWait(planPage, krsForm.locator("#form_withdraw"));
    editablePlan = true;
    await expectAlert(planPage, /rencana studi berhasil dibatalkan/i, "Batal Kirim");
    logStep("Batal Kirim", startedAt);
  } else if (await krsForm.getByRole("button", { name: /^Kirim$/i }).isVisible().catch(() => false)) {
    editablePlan = true;
  } else {
    throw new Error("Could not determine the KRS submission state.");
  }

  const targetNotice = target.page.locator(".list-group-item.notice").nth(target.noticeIndex ?? 0);
  const addButton = targetNotice.locator(`button[id="${target.buttonId}"]`);
  await addButton.waitFor({ state: "visible", timeout: 10000 });
  await submitAndWait(target.page, addButton);
  await expectAlert(target.page, target.addSuccessPattern, "Ambil");
  logStep("Ambil", startedAt);

  const submitButton = getKrsForm(planPage).getByRole("button", { name: /^Kirim$/i });
  await submitButton.waitFor({ state: "visible", timeout: 10000 });
  try {
    await submitAndWait(planPage, submitButton);
    await expectAlert(planPage, /rencana studi berhasil disimpan/i, "Kirim");
  } catch (submitError) {
    console.error(`❌ Kirim failed after Ambil: ${submitError.message}`);
    console.log("Rolling back: Hapus matkul yang baru diambil → Kirim ulang.");
    await removeTargetFromPlan(target);
    await resubmitCurrentPlan();
    editablePlan = false;
    logStep("Rollback Kirim", startedAt);
    throw new Error(`Kirim failed, ${target.courseCode} was removed, and the KRS was submitted again.`);
  }

  editablePlan = false;
  logStep("Kirim", startedAt);
}

function getKrsForm(currentPage) {
  return currentPage.locator('form[action*="/registrasi/rencanastudi/aD/2021048539"]');
}

async function submitAndWait(currentPage, button) {
  await Promise.all([
    currentPage.waitForNavigation({ waitUntil: "domcontentloaded", timeout: 15000 }),
    button.click(),
  ]);
}

async function expectAlert(currentPage, pattern, action) {
  const messages = await currentPage.locator(".alert").allInnerTexts();
  if (!messages.some((message) => pattern.test(message))) {
    throw new Error(`${action} was not confirmed by SIX: ${messages.join(" | ") || "no alert returned"}`);
  }
}

async function resubmitCurrentPlan() {
  const submitButton = getKrsForm(planPage).getByRole("button", { name: /^Kirim$/i });

  if (!(await submitButton.isVisible().catch(() => false))) {
    await submitButton.waitFor({ state: "visible", timeout: 10000 });
  }

  await submitAndWait(planPage, submitButton);
  await expectAlert(planPage, /rencana studi berhasil disimpan/i, "Safety re-submit");
}

async function removeTargetFromPlan(target) {
  await planPage.reload({ waitUntil: "domcontentloaded" });

  const removeButton = await findRemoveButton(target.courseCode);
  await removeButton.waitFor({ state: "visible", timeout: 10000 });
  await submitAndWait(planPage, removeButton);
  await expectAlert(planPage, /berhasil|dihapus|dibatalkan|diubah|disimpan/i, `Hapus ${target.courseCode}`);
}

async function findRemoveButton(courseCode) {
  const krsForm = getKrsForm(planPage);
  const courseBlock = krsForm
    .locator(`xpath=.//*[contains(normalize-space(.), "${courseCode}")]/ancestor::*[self::tr or self::li or contains(concat(" ", normalize-space(@class), " "), " list-group-item ") or contains(concat(" ", normalize-space(@class), " "), " card ") or contains(concat(" ", normalize-space(@class), " "), " row ")][1]`)
    .first();

  await courseBlock.waitFor({ state: "visible", timeout: 10000 });

  const namedRemoveButton = courseBlock
    .getByRole("button", { name: /hapus|delete|drop|batal/i })
    .first();
  if (await namedRemoveButton.isVisible().catch(() => false)) {
    return namedRemoveButton;
  }

  const submitButtons = courseBlock.locator('button[type="submit"], input[type="submit"]');
  const buttonCount = await submitButtons.count();

  for (let index = 0; index < buttonCount; index += 1) {
    const button = submitButtons.nth(index);
    const label = (await button.innerText().catch(() => "")).trim();
    const value = (await button.getAttribute("value").catch(() => "")) || "";
    const id = (await button.getAttribute("id").catch(() => "")) || "";
    const name = (await button.getAttribute("name").catch(() => "")) || "";
    const marker = `${label} ${value} ${id} ${name}`;

    if (!/kirim|form_save|form_withdraw/i.test(marker)) {
      return button;
    }
  }

  throw new Error(`Could not find Hapus button for ${courseCode}.`);
}

function logStep(action, startedAt) {
  console.log(`[${new Date().toLocaleTimeString("id-ID")}] ${action} confirmed (+${Date.now() - startedAt} ms).`);
}

function waitForEnter() {
  return new Promise((resolve) => {
    process.stdin.resume();
    process.stdin.once("data", resolve);
  });
}
