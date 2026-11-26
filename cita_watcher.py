"""
Cita Previa watcher - Madrid / Policia Toma de Huella
فقط اطلاع‌رسانی می‌کنه؛ رزرو رو خودت انجام بده.

نصب:
    pip install playwright requests python-dotenv
    playwright install --with-deps chromium

فایل .env کنار اسکریپت:
    NIE=X1234567Z
    NOMBRE=NOMBRE APELLIDO
    PAIS=IRAN            # کشور تابعیت، به اسپانیایی/انگلیسی مثل لیست سایت
    TG_TOKEN=123456:ABC...
    TG_CHAT_ID=123456789
    HEADLESS=1           # برای تست اولیه 0 بگذار

cron (هر ۷ دقیقه):
    */7 * * * * cd /home/user/cita && /usr/bin/python3 cita_watcher.py >> log.txt 2>&1
"""
import os
import sys
import time
import datetime as dt

import requests
from dotenv import load_dotenv
from playwright.sync_api import sync_playwright, TimeoutError as PWTimeout

load_dotenv()

URL = "https://icp.administracionelectronica.gob.es/icpplustiem/index.html"
PROVINCIA = "Madrid"
TRAMITE_KEYWORD = "TOMA DE HUELLA"

NIE = os.environ["NIE"]
NOMBRE = os.environ["NOMBRE"]
PAIS = os.environ.get("PAIS", "")
TG_TOKEN = os.environ["TG_TOKEN"]
TG_CHAT_ID = os.environ["TG_CHAT_ID"]
HEADLESS = os.environ.get("HEADLESS", "1") == "1"

NO_CITAS_TEXT = "no hay citas disponibles"


def log(msg):
    print(f"[{dt.datetime.now():%Y-%m-%d %H:%M:%S}] {msg}", flush=True)


def notify(text):
    try:
        requests.post(
            f"https://api.telegram.org/bot{TG_TOKEN}/sendMessage",
            data={"chat_id": TG_CHAT_ID, "text": text},
            timeout=15,
        )
    except Exception as e:
        log(f"Telegram error: {e}")


def dump(page, name):
    """HTML و اسکرین‌شات هر مرحله رو برای دیباگ ذخیره می‌کنه."""
    try:
        open(f"step_{name}.html", "w", encoding="utf-8").write(page.content())
        page.screenshot(path=f"step_{name}.png", full_page=True)
    except Exception as e:
        log(f"dump error: {e}")


def click_first(page, selectors, what=""):
    """اولین دکمه‌ای که روی صفحه وجود داره رو کلیک می‌کنه."""
    for sel in selectors:
        if page.locator(sel).count() and page.locator(sel).first.is_visible():
            log(f"کلیک روی {what or sel} ({sel})")
            page.locator(sel).first.click()
            return
    raise RuntimeError(f"دکمه {what} پیدا نشد؛ انتخابگرهای امتحان‌شده: {selectors}")


def select_in_any(page, base_selector, keyword):
    """بین همه select‌های مطابق base_selector، اونی که گزینه‌ای با keyword داره پیدا و انتخاب می‌کنه."""
    loc = page.locator(base_selector)
    for i in range(loc.count()):
        sel = loc.nth(i)
        options = sel.locator("option").all_inner_texts()
        for opt in options:
            if keyword.lower() in opt.lower():
                sel.select_option(label=opt.strip())
                log(f"انتخاب شد: {opt.strip()}")
                return opt
    raise RuntimeError(f"گزینه '{keyword}' در هیچ select پیدا نشد")


def select_by_keyword(page, selector, keyword):
    """در یک select، گزینه‌ای که متنش شامل keyword هست رو انتخاب می‌کنه."""
    options = page.locator(f"{selector} option").all_inner_texts()
    for opt in options:
        if keyword.lower() in opt.lower():
            page.select_option(selector, label=opt.strip())
            return opt
    raise RuntimeError(f"گزینه '{keyword}' در {selector} پیدا نشد")


def check(page):
    log("مرحله 0: باز کردن سایت")
    page.goto(URL, wait_until="domcontentloaded", timeout=60000)
    try:
        page.wait_for_load_state("networkidle", timeout=30000)
    except PWTimeout:
        pass
    try:
        page.wait_for_selector("select#form option", state="attached", timeout=30000)
    except PWTimeout:
        html = page.content()
        open("debug.html", "w", encoding="utf-8").write(html)
        page.screenshot(path="error.png", full_page=True)
        txt = page.inner_text("body")[:500] if page.locator("body").count() else ""
        log(f"لیست استان‌ها لود نشد. عنوان: {page.title()!r} | طول HTML: {len(html)}")
        log(f"متن صفحه: {txt!r}")
        raise RuntimeError("صفحه اصلی درست لود نشد (فایل debug.html ذخیره شد)")
    log(f"آدرس فعلی: {page.url} | عنوان: {page.title()!r}")

    log("مرحله 1: استان")
    dump(page, "1_provincia")
    page.select_option("select#form", value="/icpplustiem/citar?p=28&locale=es")
    page.click("#btnAceptar")
    page.wait_for_load_state("domcontentloaded")

    log("مرحله 2: trámite")
    page.wait_for_selector("select[id^='tramiteGrupo']")
    dump(page, "2_tramite")
    # value=4010 -> POLICIA - TOMA DE HUELLA (EXPEDICION DE TARJETA) INICIAL, RENOVACION, DUPLICADO Y LEY 14/2013
    page.locator('select[id="tramiteGrupo[1]"]').select_option(value="4010")
    log("trámite انتخاب شد: TOMA DE HUELLA (4010)")
    page.click("#btnAceptar")

    log("مرحله 3: Entrar")
    page.wait_for_selector("#btnEntrar")
    dump(page, "3_entrar")
    page.click("#btnEntrar")

    log("مرحله 4: فرم مشخصات")
    page.wait_for_selector("#txtIdCitado")
    dump(page, "4_formulario")
    page.check("#rdbTipoDocNie")
    page.fill("#txtIdCitado", NIE)
    page.fill("#txtDesCitado", NOMBRE)
    if PAIS and page.locator("#txtPaisNac").count():
        select_by_keyword(page, "#txtPaisNac", PAIS)
    dump(page, "4b_formulario_pleno")
    click_first(page, ["#btnEnviar", "#btnAceptar", "input[value='Aceptar']"], "Aceptar")
    page.wait_for_load_state("domcontentloaded")
    time.sleep(2)

    log("مرحله 5: بررسی نتیجه / Solicitar cita")
    dump(page, "5_solicitar")
    text5 = page.inner_text("body").lower()
    log(f"متن صفحه (۳۰۰ کاراکتر اول): {text5[:300]!r}")
    if NO_CITAS_TEXT in text5:
        dump(page, "6_resultado")
        return False, text5
    solicitar = ["input[value*='Solicitar' i]", "button:has-text('Solicitar')", "#btnEnviar"]
    if any(page.locator(sel).count() for sel in solicitar):
        click_first(page, solicitar, "Solicitar Cita")
        page.wait_for_load_state("domcontentloaded")
        time.sleep(2)
    else:
        log("دکمه Solicitar Cita نبود؛ همین صفحه به‌عنوان نتیجه بررسی می‌شه")

    dump(page, "6_resultado")
    body = page.inner_text("body").lower()
    if NO_CITAS_TEXT in body:
        return False, body
    # برای اینکه هشدار الکی نده: فقط وقتی صفحه شامل انتخاب دفتر/وقت باشه
    if "oficina" in body and ("seleccion" in body or "selecciona" in body or "hora" in body):
        return True, body
    log(f"نتیجه نامشخص (هشدار فرستاده نمی‌شه). متن صفحه: {body[:400]!r}")
    return False, body


def main():
    with sync_playwright() as p:
        args = ["--disable-blink-features=AutomationControlled"]
        try:
            # Chrome واقعی نصب‌شده روی سیستم (کمتر بلاک می‌شه)
            browser = p.chromium.launch(headless=HEADLESS, channel="chrome", args=args)
        except Exception:
            log("Chrome پیدا نشد، با Chromium خود Playwright اجرا می‌شه")
            browser = p.chromium.launch(headless=HEADLESS, args=args)
        page = browser.new_context(locale="es-ES").new_page()
        page.set_default_timeout(60000)
        try:
            available, body = check(page)
        except Exception as e:
            log(f"خطا: {type(e).__name__}: {e}")
            try:
                log(f"آدرس هنگام خطا: {page.url}")
                dump(page, "error")
            except Exception:
                pass
            if not HEADLESS:
                input("خطا رخ داد. پنجره رو ببین و بعد Enter بزن تا بسته بشه... ")
            browser.close()
            sys.exit(1)

        if available:
            log("احتمالاً وقت موجوده!")
            page.screenshot(path="available.png", full_page=True)
            notify("🟢 Cita Previa Madrid (Toma de huella): ظاهراً وقت موجوده! همین الان وارد سایت شو:\n" + URL)
        else:
            log("وقتی نیست.")
        if not HEADLESS:
            input("تموم شد. Enter بزن تا پنجره بسته بشه... ")
        browser.close()


if __name__ == "__main__":
    main()