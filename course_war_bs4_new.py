import os
import re
import subprocess
import sys
import time
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Optional, Pattern, Set
from urllib.parse import urldefrag, urljoin

import requests
from bs4 import BeautifulSoup


RETRY_DELAY_SECONDS = 2.0
TOO_MANY_REQUESTS_RETRY_SECONDS = 60.0
PLAN_URL = "https://six.itb.ac.id/app/mahasiswa:11423061+2026-1/registrasi/rencanastudi/2021084498"
PLAN_FORM_ACTION_FRAGMENT = "/registrasi/rencanastudi/aD/2021084498"
FULL_QUOTA_PATTERN = re.compile(r"kuota\s+penuh", re.I)


@dataclass
class Target:
    label: str
    url: str
    add_success_pattern: Pattern[str]
    notice_index: int = 0
    course_code: Optional[str] = None
    available: int = 0
    button_id: Optional[str] = None
    page_soup: Optional[BeautifulSoup] = None


@dataclass
class Capacity:
    quota: int
    applicants: int
    available: int
    button_id: str
    course_code: Optional[str]


TARGETS = [
    Target(
        course_code="DK3014",
        label="DK3014 / class 02",
        notice_index=1,
        url="https://six.itb.ac.id/app/mahasiswa:18223113+2026-1/registrasI/mk/2021048539/kelas/50713?fakultas=FSRD&prodi=174#50713",
        add_success_pattern=re.compile(r"berhasil ditambahkan", re.I),
    ),
]


session = requests.Session()
editable_plan = False


def enable_cloudflare_warp() -> bool:
    """Menyalakan VPN Cloudflare WARP"""
    try:
        subprocess.run(["warp-cli", "connect"], capture_output=True, text=True, check=True)
        print("  [VPN] Cloudflare WARP berhasil diaktifkan.")
        return True
    except Exception as e:
        print(f"  [VPN ERROR] Gagal menyalakan Cloudflare WARP: {e}")
        return False


def disable_cloudflare_warp() -> bool:
    """Mematikan VPN Cloudflare WARP"""
    try:
        subprocess.run(["warp-cli", "disconnect"], capture_output=True, text=True, check=True)
        print("  [VPN] Cloudflare WARP berhasil dimatikan.")
        return True
    except Exception as e:
        print(f"  [VPN ERROR] Gagal mematikan Cloudflare WARP: {e}")
        return False


def main() -> int:
    configure_session()

    print("\n==========================================")
    print(" SIX COURSE WAR - BEAUTIFULSOUP")
    print("==========================================\n")
    print(f"This will poll with a {RETRY_DELAY_SECONDS:.1f}s retry delay. The first available target wins:")
    print("Batal Kirim -> Ambil -> Kirim.\n")
    print("Starting seat watch now.\n")

    tmr_count = 0
    warp_is_on = False  # Menyimpan status kondisi WARP (False = mati, True = menyala)

    while True:
        try:
            target = get_first_available_target()
        except requests.HTTPError as error:
            if error.response is None or error.response.status_code != 429:
                raise

            tmr_count += 1
            now = datetime.now().strftime("%H:%M:%S")
            print(
                f"[{now}] [TMR #{tmr_count}] Too Many Requests. "
                f"Retrying in {TOO_MANY_REQUESTS_RETRY_SECONDS:.0f}s..."
            )

            # Logika Toggle WARP jika TMR > 3
            if tmr_count > 3:
                if not warp_is_on:
                    print(f"[{now}] [ACTION] TMR > 3 dan WARP mati. Menyalakan Cloudflare WARP...")
                    if enable_cloudflare_warp():
                        warp_is_on = True
                        tmr_count = 0  # Reset counter agar mulai hitung dari 0 dengan koneksi baru
                        time.sleep(5)  # Jeda stabilisasi routing jaringan
                else:
                    print(f"[{now}] [ACTION] TMR > 3 dan WARP nyala. Mematikan Cloudflare WARP...")
                    if disable_cloudflare_warp():
                        warp_is_on = False
                        tmr_count = 0  # Reset counter agar mulai hitung dari 0 dengan koneksi baru
                        time.sleep(5)  # Jeda stabilisasi routing jaringan

            time.sleep(TOO_MANY_REQUESTS_RETRY_SECONDS)
            continue

        now = datetime.now().strftime("%H:%M:%S")

        if target is None:
            print(f"[{now}] All target classes are full. Retrying in {RETRY_DELAY_SECONDS:.1f}s...")
            time.sleep(RETRY_DELAY_SECONDS)
            continue

        print(f"[{now}] {target.label} seat found ({target.available} available). Starting registration...")
        register_target(target)
        print(f"\nOK {target.label} was added and the KRS was submitted successfully.")
        return 0


def configure_session() -> None:
    khongguan = os.environ.get("SIX_KHONGGUAN", "").strip()
    nissin = os.environ.get("SIX_NISSIN", "").strip()
    missing = [
        name
        for name, value in (("SIX_KHONGGUAN", khongguan), ("SIX_NISSIN", nissin))
        if not value
    ]
    if missing:
        raise RuntimeError(
            f"Missing cookie environment variable(s): {', '.join(missing)}. "
            "Set both values from the logged-in SIX browser tab: "
            "$env:SIX_KHONGGUAN='value'; $env:SIX_NISSIN='value'"
        )

    configure_http_session(session, khongguan, nissin)


def configure_http_session(current_session: requests.Session, khongguan: str, nissin: str) -> None:
    current_session.headers.update(
        {
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126 Safari/537.36"
            ),
            "Accept-Language": "id-ID,id;q=0.9,en-US;q=0.8,en;q=0.7",
        }
    )
    current_session.cookies.set("khongguan", khongguan, domain="six.itb.ac.id", path="/")
    current_session.cookies.set("nissin", nissin, domain="six.itb.ac.id", path="/")


def get_first_available_target() -> Optional[Target]:
    for target in TARGETS:
        soup = get_soup(target.url)
        target.page_soup = soup
        capacity = read_capacity(soup, target.notice_index)
        if capacity is None:
            target.available = 0
            target.button_id = None
            continue

        target.available = capacity.available
        target.button_id = capacity.button_id
        target.course_code = target.course_code or capacity.course_code
        if not target.course_code:
            raise RuntimeError(f"Could not read the course code for {target.label}.")

        if target.label.startswith("class "):
            target.label = f"{target.course_code} / {target.label}"

        if target.available > 0:
            return target

    return None


def read_capacity(soup: BeautifulSoup, notice_index: int = 0) -> Optional[Capacity]:
    notices = soup.select(".list-group-item.notice")
    if not notices:
        return None
    if notice_index >= len(notices):
        raise RuntimeError(
            f"Target class element #{notice_index + 1} was not found; "
            f"the page only contains {len(notices)} class element(s)."
        )

    notice = notices[notice_index]

    notice_text = notice.get_text(" ", strip=True)
    page_text = soup.get_text(" ", strip=True)
    quota_match = re.search(r"Kuota\s*(\d+)", notice_text, re.I)
    applicants_match = re.search(r"Pendaftar\s*(\d+)", notice_text, re.I)
    course_match = re.search(r"\b[A-Z]{2}\d{4}\b", page_text)
    button = notice.select_one('button[type="submit"], input[type="submit"]')

    if quota_match is None or applicants_match is None or button is None or not button.get("id"):
        raise RuntimeError("Could not read target capacity or its Ambil button.")

    quota = int(quota_match.group(1))
    applicants = int(applicants_match.group(1))
    return Capacity(
        quota=quota,
        applicants=applicants,
        available=quota - applicants,
        button_id=str(button.get("id", "")),
        course_code=course_match.group(0) if course_match else None,
    )


def register_target(target: Target) -> None:
    global editable_plan

    started_at = time.monotonic()
    plan_soup = get_soup(PLAN_URL)
    krs_form = get_krs_form(plan_soup)

    withdraw_button = krs_form.select_one("#form_withdraw")
    if withdraw_button is not None:
        plan_soup = submit_form(PLAN_URL, krs_form, withdraw_button)
        editable_plan = True
        expect_editable_plan(plan_soup, "Batal Kirim")
        log_step("Batal Kirim", started_at)
    elif find_button_by_text(krs_form, re.compile(r"^Kirim$", re.I)) is not None:
        editable_plan = True
    else:
        raise RuntimeError("Could not determine the KRS submission state.")

    target_soup = target.page_soup or get_soup(target.url)
    target.page_soup = None
    add_button = target_soup.find(id=target.button_id)
    if add_button is None:
        raise RuntimeError(f"Could not find Ambil button for {target.course_code}.")

    submit_form(target.url, find_parent_form(add_button), add_button, refresh_after_redirect=False)

    plan_soup = get_soup(PLAN_URL)
    expect_target_in_plan(plan_soup, target)
    log_step("Ambil", started_at)

    submit_button = find_button_by_text(get_krs_form(plan_soup), re.compile(r"^Kirim$", re.I))
    if submit_button is None:
        raise RuntimeError("Could not find Kirim button.")

    try:
        plan_soup = submit_form(PLAN_URL, get_krs_form(plan_soup), submit_button)
        expect_submitted_plan(plan_soup, "Kirim")
    except Exception as submit_error:
        print(f"Kirim failed after Ambil: {submit_error}")
        print("Checking the KRS for courses marked 'Kuota penuh' before rollback.")
        removed_courses = remove_full_courses_or_target(target)
        resubmit_current_plan()
        editable_plan = False
        log_step("Rollback Kirim", started_at)
        raise RuntimeError(
            f"Kirim failed, {', '.join(removed_courses)} was removed, and the KRS was submitted again."
        ) from submit_error

    editable_plan = False
    log_step("Kirim", started_at)


def remove_target_from_plan(target: Target) -> None:
    plan_soup = get_soup(PLAN_URL)
    remove_button = find_remove_button(plan_soup, target.course_code or target.label)
    remove_soup = submit_form(PLAN_URL, find_parent_form(remove_button), remove_button)
    expect_target_removed(remove_soup, target)


def remove_full_courses_or_target(target: Target) -> list[str]:
    removed_courses: list[str] = []

    for _ in range(20):
        plan_soup = get_soup(PLAN_URL)
        full_course = find_full_quota_remove_button(plan_soup)
        if full_course is None:
            break

        remove_button, course_label = full_course
        print(f"Kuota penuh detected for {course_label}. Removing it.")
        full_count = len(plan_soup.find_all(string=FULL_QUOTA_PATTERN))
        remove_soup = submit_form(PLAN_URL, find_parent_form(remove_button), remove_button)
        if len(remove_soup.find_all(string=FULL_QUOTA_PATTERN)) >= full_count:
            raise RuntimeError(f"Hapus {course_label} did not clear its 'Kuota penuh' marker.")
        removed_courses.append(course_label)
    else:
        raise RuntimeError("Too many courses marked 'Kuota penuh'; rollback was stopped.")

    if removed_courses:
        return removed_courses

    fallback_label = target.course_code or target.label
    print(f"No 'Kuota penuh' marker found. Removing the newly added target {fallback_label}.")
    remove_target_from_plan(target)
    return [fallback_label]


def resubmit_current_plan() -> None:
    plan_soup = get_soup(PLAN_URL)
    submit_button = find_button_by_text(get_krs_form(plan_soup), re.compile(r"^Kirim$", re.I))
    if submit_button is None:
        raise RuntimeError("Could not find Kirim button for safety re-submit.")

    result_soup = submit_form(PLAN_URL, find_parent_form(submit_button), submit_button)
    expect_submitted_plan(result_soup, "Safety re-submit")


def get_soup(url: str, current_session: requests.Session = session) -> BeautifulSoup:
    response = current_session.get(url, headers={"Referer": PLAN_URL}, timeout=15)
    response.raise_for_status()
    return BeautifulSoup(response.text, "html.parser")


def submit_form(
    page_url: str,
    form: Any,
    clicked_button: Any,
    refresh_after_redirect: bool = True,
) -> BeautifulSoup:
    action = clicked_button.get("formaction") or form.get("action") or page_url
    method = (clicked_button.get("formmethod") or form.get("method") or "get").lower()
    url = urldefrag(urljoin(page_url, action)).url
    data = collect_form_data(form, clicked_button)

    if method == "post":
        response = session.post(
            url,
            data=data,
            headers={"Referer": page_url, "Origin": "https://six.itb.ac.id"},
            timeout=15,
            allow_redirects=False,
        )
        if refresh_after_redirect and (response.is_redirect or response.is_permanent_redirect):
            response = session.get(page_url, headers={"Referer": url}, timeout=15)
    else:
        response = session.get(url, params=data, headers={"Referer": page_url}, timeout=15)

    response.raise_for_status()
    return BeautifulSoup(response.text, "html.parser")


def collect_form_data(form: Any, clicked_button: Any) -> list[tuple[str, str]]:
    data: list[tuple[str, str]] = []

    for field in form.select("input, select, textarea"):
        name = field.get("name")
        if not name or field.has_attr("disabled"):
            continue

        tag_name = field.name.lower()
        input_type = (field.get("type") or "").lower()

        if tag_name == "input" and input_type in {"submit", "button", "image", "reset", "file"}:
            continue
        if tag_name == "input" and input_type in {"checkbox", "radio"} and not field.has_attr("checked"):
            continue

        if tag_name == "select":
            selected_options = field.find_all("option", selected=True)
            if not selected_options and not field.has_attr("multiple"):
                first_option = field.find("option")
                selected_options = [first_option] if first_option is not None else []
            for option in selected_options:
                data.append((name, option.get("value", option.get_text(strip=True))))
        elif tag_name == "textarea":
            data.append((name, field.get_text()))
        else:
            data.append((name, field.get("value", "")))

    button_name = clicked_button.get("name")
    if button_name:
        data.append((button_name, clicked_button.get("value", "")))

    return data


def get_krs_form(soup: BeautifulSoup):
    form = soup.find("form", action=re.compile(re.escape(PLAN_FORM_ACTION_FRAGMENT)))
    if form is None:
        raise RuntimeError("Could not find KRS form.")
    return form


def find_parent_form(element: Any):
    form_id = element.get("form")
    if form_id:
        document = element
        while document.parent is not None:
            document = document.parent
        form = document.find("form", id=form_id)
        if form is not None:
            return form

    form = element.find_parent("form")
    if form is None:
        raise RuntimeError("Clicked button is not inside a form.")
    return form


def find_button_by_text(root: Any, pattern: Pattern[str]):
    for button in root.select('button, input[type="submit"]'):
        label = button.get_text(" ", strip=True) or button.get("value", "")
        if pattern.search(label):
            return button
    return None


def find_remove_button(soup: BeautifulSoup, course_code: str):
    krs_form = get_krs_form(soup)
    course_text = krs_form.find(string=re.compile(re.escape(course_code)))
    if course_text is None:
        raise RuntimeError(f"Could not find {course_code} in the KRS form.")

    block = course_text.parent
    while block is not None and block.name != "form":
        buttons = block.select('button, input[type="submit"]')
        for button in buttons:
            label = button.get_text(" ", strip=True) or button.get("value", "")
            marker = " ".join(
                [label, button.get("id", ""), button.get("name", ""), " ".join(button.get("class", []))]
            )
            if re.search(r"hapus|delete|drop|batal", marker, re.I):
                return button

        if block.name in {"tr", "li"} or has_any_class(block, {"list-group-item", "card", "row"}):
            for button in buttons:
                marker = " ".join([button.get_text(" ", strip=True), button.get("value", ""), button.get("id", "")])
                if not re.search(r"kirim|form_save|form_withdraw", marker, re.I):
                    return button

        block = block.parent

    raise RuntimeError(f"Could not find Hapus button for {course_code}.")


def find_full_quota_remove_button(soup: BeautifulSoup):
    for full_text in soup.find_all(string=FULL_QUOTA_PATTERN):
        block = full_text.parent
        while block is not None and block.name not in {"html", "body"}:
            is_course_block = block.name in {"tr", "li"} or has_any_class(
                block, {"list-group-item", "card", "row"}
            )
            if is_course_block:
                remove_button = find_explicit_remove_button(block)
                if remove_button is not None:
                    block_text = " ".join(block.get_text(" ", strip=True).split())
                    course_match = re.search(r"\b[A-Z]{2}\d{4}\b", block_text)
                    course_label = course_match.group(0) if course_match else "course marked Kuota penuh"
                    return remove_button, course_label
            block = block.parent
    return None


def find_explicit_remove_button(root: Any):
    for button in root.select('button, input[type="submit"]'):
        marker = " ".join(
            [
                button.get_text(" ", strip=True) or button.get("value", ""),
                button.get("id", ""),
                button.get("name", ""),
                " ".join(button.get("class", [])),
            ]
        )
        if re.search(r"hapus|delete|drop", marker, re.I):
            return button
    return None


def has_any_class(element: Any, names: Set[str]) -> bool:
    classes = element.get("class", [])
    if isinstance(classes, str):
        classes = [classes]
    return bool(set(classes) & names)


def expect_alert(soup: BeautifulSoup, pattern: Pattern[str], action: str) -> None:
    messages = [alert.get_text(" ", strip=True) for alert in soup.select(".alert")]
    if not any(pattern.search(message) for message in messages):
        raise RuntimeError(f"{action} was not confirmed by SIX: {' | '.join(messages) or 'no alert returned'}")


def expect_target_added(soup: BeautifulSoup, target: Target) -> None:
    messages = [alert.get_text(" ", strip=True) for alert in soup.select(".alert")]
    if any(target.add_success_pattern.search(message) for message in messages):
        return

    if find_button_by_text(soup, re.compile(r"^Hapus$", re.I)) is None:
        raise RuntimeError(f"Ambil was not confirmed by SIX: {' | '.join(messages) or 'target is not marked as added'}")


def expect_target_in_plan(soup: BeautifulSoup, target: Target) -> None:
    course_code = target.course_code or target.label
    if not re.search(re.escape(course_code), get_krs_form(soup).get_text(" ", strip=True), re.I):
        raise RuntimeError(f"Ambil {course_code} was not confirmed: target is not in the KRS")


def expect_target_removed(soup: BeautifulSoup, target: Target) -> None:
    course_code = target.course_code or target.label
    if re.search(re.escape(course_code), get_krs_form(soup).get_text(" ", strip=True), re.I):
        raise RuntimeError(f"Hapus {course_code} was not confirmed by SIX: target is still in the KRS")


def expect_editable_plan(soup: BeautifulSoup, action: str) -> None:
    form = get_krs_form(soup)
    if find_button_by_text(form, re.compile(r"^Kirim$", re.I)) is None:
        raise RuntimeError(f"{action} did not put the KRS into editable state: {get_alert_messages(soup)}")


def expect_submitted_plan(soup: BeautifulSoup, action: str) -> None:
    form = get_krs_form(soup)
    if form.select_one("#form_withdraw") is None:
        raise RuntimeError(f"{action} did not put the KRS into submitted state: {get_alert_messages(soup)}")


def get_alert_messages(soup: BeautifulSoup) -> str:
    messages = [alert.get_text(" ", strip=True) for alert in soup.select(".alert")]
    return " | ".join(messages) or "no alert returned"


def log_step(action: str, started_at: float) -> None:
    elapsed_ms = int((time.monotonic() - started_at) * 1000)
    print(f"[{datetime.now().strftime('%H:%M:%S')}] {action} confirmed (+{elapsed_ms} ms).")


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        raise SystemExit(130)
    except Exception as error:
        print(f"\nERROR: {error}", file=sys.stderr)

        if editable_plan:
            try:
                resubmit_current_plan()
                print("OK Safety re-submit completed.")
            except Exception as resubmit_error:
                print(f"ERROR Safety re-submit failed: {resubmit_error}", file=sys.stderr)

        raise SystemExit(1)
