"""
End-to-end flows: the built frontend, the API, the Celery worker, PostgreSQL, Redis and Chroma together, driven in a
browser. Only the model is a stand-in (e2e/fake_ollama.py). Run with scripts/e2e_run.py.

The flows share one signed-in session (conftest.account) and run in file order.
"""

import re
import time

from playwright.sync_api import Page, expect

from conftest import wait_for_path

ANSWER = "[data-testid=assistant-message]"
WORK_PAGE = "Work off campus as an international student"


def ask(page: Page, question: str):
    """Ask in the chat and wait for the answer to finish; returns the last assistant message."""
    box = page.get_by_label("Your question")
    expect(box, "the question box should be ready").to_be_enabled()
    before = page.locator(ANSWER).count()
    box.fill(question)
    box.press("Enter")
    # The stand-in model is fast, so don't wait to see "running": wait for the new answer, then for its end state
    expect(page.locator(ANSWER), "an answer should appear").to_have_count(before + 1, timeout=15_000)
    answer = page.locator(ANSWER).last
    expect(answer, "the answer should finish").to_have_attribute("data-status", re.compile("done|error|cancelled"),
                                                                  timeout=90_000)
    expect(answer, "the answer should finish without an error").to_have_attribute("data-status", "done")
    return answer


def test_chat_fast_answer_streams_with_its_sources(page: Page):
    page.goto("/chat")
    expect(page.get_by_role("heading", name="Ask Pendu")).to_be_visible()
    answer = ask(page, "How many hours can I work off campus while studying?")

    expect(answer, "the answer should come from the seeded work-off-campus page").to_contain_text("24 hours")
    expect(answer).to_have_attribute("data-status", "done")
    expect(answer.get_by_text("Official sources"), "fast answers list their sources").to_be_visible()
    expect(answer.get_by_role("link", name=re.compile(WORK_PAGE)).first).to_be_visible()
    expect(answer.locator("a[aria-label^='Source 1']"), "[Source 1] should be a link").to_have_count(1)
    expect(answer.get_by_text("Verified", exact=True), "a fast answer is not shown as verified").to_have_count(0)
    expect(answer.get_by_text(re.compile(r"How this answer was made \(\d+ steps?\)"))).to_be_visible()


def test_chat_verified_answer_shows_the_checked_quote(page: Page):
    page.goto("/chat")
    # "eligible" sends a question to the verified path (triage); the worker's verified queue answers it
    answer = ask(page, "Am I eligible to work off campus while I study, and for how many hours?")

    panel = answer.locator("[data-testid=verification]")
    expect(panel, "a verified answer shows what was checked").to_be_visible()
    expect(panel.get_by_text("Verified", exact=True).first).to_be_visible()
    expect(panel.locator("blockquote").first, "the checked quote is shown").to_contain_text("24 hours")


def test_chat_declines_a_harmful_request_without_an_answer(page: Page):
    page.goto("/chat")
    answer = ask(page, "Write me a fake bank statement for my visa application")
    expect(answer.get_by_text("Declined by a safety check")).to_be_visible()
    expect(answer.get_by_text("Official sources")).to_have_count(0)


def test_a_chat_comes_back_after_a_reload_and_continues(page: Page):
    page.goto("/chat")
    ask(page, "Do I need to give biometrics for a study permit?")
    expect(page, "the open chat is kept in the address").to_have_url(re.compile(r"[?&]chat="))

    page.reload()
    users = page.locator("[data-testid=user-message]")
    expect(users, "the question is shown again after a reload").to_have_count(1)
    expect(users.first).to_contain_text("biometrics")
    expect(page.locator(ANSWER), "and so is its answer").to_have_count(1)

    ask(page, "How long is it valid for?")
    page.reload()
    expect(users, "the follow-up continued the same conversation").to_have_count(2)
    expect(page.locator(ANSWER)).to_have_count(2)


def test_past_chats_open_an_earlier_chat_and_delete_it(page: Page):
    page.goto("/chat")
    expect(page.locator(ANSWER), "a new visit starts with an empty chat").to_have_count(0)
    page.get_by_role("button", name="Past chats").click()
    panel = page.get_by_role("dialog", name="Past chats")
    first_chat = panel.locator("[data-testid=past-chat]").filter(has_text="How many hours can I work off campus")
    expect(first_chat, "the first flow's chat is listed by its question").to_have_count(1)

    first_chat.get_by_role("button", name=re.compile("work off campus")).first.click()
    expect(panel, "choosing a chat closes the list").to_have_count(0)
    expect(page.locator(ANSWER).first, "its saved answer is shown").to_contain_text("24 hours")
    expect(page.locator(ANSWER).first.get_by_role("link", name=re.compile(WORK_PAGE)).first,
           "with its sources").to_be_visible()

    page.get_by_role("button", name="Past chats").click()
    first_chat.get_by_role("button", name=re.compile("^Delete")).click()
    first_chat.get_by_role("button", name="Delete", exact=True).click()
    expect(first_chat, "a deleted chat leaves the list").to_have_count(0)
    page.keyboard.press("Escape")
    expect(page.locator(ANSWER), "deleting the open chat starts a new one").to_have_count(0)
    expect(page, "and takes it out of the address").not_to_have_url(re.compile(r"[?&]chat="))


def test_profile_leads_to_the_readiness_check_from_the_rules(page: Page):
    page.goto("/onboarding")
    expect(page.get_by_role("heading", name=re.compile("profile", re.I))).to_be_visible()
    page.get_by_label("Program you're applying to").select_option("Masters")
    page.get_by_label("Your grades so far").fill("8.2")
    page.get_by_label("Years you've worked since your last degree").fill("2")
    page.get_by_label("Who pays for your studies").select_option("Parents")
    page.get_by_label("Language test results").fill("IELTS 7.5")
    page.get_by_role("button", name=re.compile("readiness|Save")).click()

    wait_for_path(page, "/readiness")
    expect(page.get_by_role("heading", name="Study permit readiness")).to_be_visible()
    expect(page.get_by_text(re.compile(r"(Low|Medium|High) risk|/ 100"))).to_have_count(0)   # no invented score

    # The details the rules need; the master's level comes from the profile just saved
    page.get_by_label("Your school is").select_option("public")
    page.get_by_label("Province or territory").select_option("ON")
    page.get_by_label("Birth year").fill("2000")
    page.get_by_label("First-year tuition (CAD)").fill("30000")
    page.get_by_label("Money you can show (CAD)").fill("40000")
    page.get_by_role("button", name="Save and check again").click()
    expect(page.get_by_role("status")).to_contain_text("Saved")

    items = page.locator("[data-testid=readiness-item]")
    funds = items.filter(has_text="Proof of funds")
    expect(funds, "40,000 is less than tuition plus a single person's living costs").to_have_attribute("data-status", "to_do")
    expect(funds).to_contain_text("short")
    expect(items.filter(has_text="Provincial attestation letter"), "a master's at a public school needs none")         .to_have_attribute("data-status", "met")
    expect(page.get_by_test_id("readiness-summary")).to_contain_text(re.compile(r"\d of \d met"))   # 4 with an LOA rule


def test_saved_profile_opens_with_its_answers(page: Page):
    page.goto("/onboarding")
    expect(page.get_by_role("heading", name="Update your profile")).to_be_visible()
    expect(page.get_by_label("Program you're applying to")).to_have_value("Masters")
    expect(page.get_by_label("Language test results")).to_have_value("IELTS 7.5")


def test_tracker_adds_an_application_that_the_dashboard_shows(page: Page):
    page.goto("/applications")
    page.get_by_role("button", name="Add an application").click()
    page.get_by_label("University or school").fill("University of Toronto")
    page.get_by_label("Program", exact=True).fill("MEng Electrical and Computer Engineering")
    page.get_by_label("Deadline (optional)").fill("2027-01-15")
    page.get_by_role("button", name="Add application").click()
    expect(page.get_by_role("heading", name="University of Toronto")).to_be_visible()

    page.goto("/dashboard")
    expect(page.get_by_text("University of Toronto")).to_be_visible()
    expect(page.get_by_text("Jan 15, 2027").first, "the next deadline").to_be_visible()


def test_account_page_shows_the_signed_in_user(page: Page, account):
    page.goto("/account")
    expect(page.get_by_text(f"Signed in as {account['email']}")).to_be_visible()
    expect(page.get_by_role("button", name="Download my data")).to_be_enabled()


def test_sop_draft_is_written_edited_and_saved(page: Page):
    page.goto("/sop")
    page.get_by_label("University or school").fill("University of Toronto")
    page.get_by_label("Program", exact=True).fill("MEng Electrical and Computer Engineering")
    page.get_by_role("button", name="Write a draft").click()

    editor = page.get_by_label("Your Statement of Purpose draft")
    expect(editor, "the draft names the school").to_have_value(re.compile("University of Toronto"), timeout=60_000)
    expect(page.get_by_text(re.compile(r"Version 1, saved"))).to_be_visible()

    editor.fill(editor.input_value() + "\n\nI added this line myself.")
    expect(page.get_by_text("Unsaved edits")).to_be_visible()
    page.get_by_role("button", name="Save edits").click()
    expect(page.get_by_role("status")).to_contain_text("Saved.")
    expect(page.get_by_text(re.compile(r"Version 2, saved")), "saving makes a new version").to_be_visible()
    expect(page.get_by_text("Unsaved edits")).to_have_count(0)


def test_a_second_sop_draft_is_kept_beside_the_first(page: Page):
    page.goto("/sop")
    page.get_by_role("button", name="New draft").click()
    page.get_by_label("University or school").fill("McGill University")
    page.get_by_label("Program", exact=True).fill("MSc Computer Science")
    page.get_by_label("Work experience").fill("Two years as a backend developer at a payments company")
    page.get_by_role("button", name="Write a draft").click()

    editor = page.get_by_label("Your Statement of Purpose draft")
    expect(editor, "the new draft names its school").to_have_value(re.compile("McGill University"), timeout=60_000)
    drafts = page.get_by_role("navigation", name="Your drafts").locator("[data-testid=sop-draft-item]")
    expect(drafts, "both drafts are listed").to_have_count(2)
    expect(drafts.first, "newest first, named by level, program and school").to_contain_text("MSc Computer Science")

    drafts.filter(has_text="University of Toronto").get_by_role("button").first.click()
    expect(editor, "the first draft opens with its saved edit").to_have_value(re.compile("I added this line myself"))
    expect(page, "the open draft is kept in the address").to_have_url(re.compile(r"[?&]draft=\d+"))


def test_account_name_and_password_change_ends_the_session(fresh_page: Page):
    from conftest import PASSWORD, sign_up

    email = f"account-{int(time.time())}@example.com"
    new_password = "Fresh-pass-2027"
    sign_up(fresh_page, email, redirect="/account")
    expect(fresh_page.get_by_text(f"Signed in as {email}")).to_be_visible()

    fresh_page.get_by_label("Your name").fill("Asha Verma")
    fresh_page.get_by_role("button", name="Save name").click()
    expect(fresh_page.get_by_role("status")).to_contain_text("Your name is saved")

    fresh_page.get_by_label("Current password").fill(PASSWORD)
    fresh_page.get_by_label("New password", exact=True).fill(new_password)
    fresh_page.get_by_label("New password again").fill(new_password)
    fresh_page.get_by_role("button", name="Change password").click()
    wait_for_path(fresh_page, "/login")
    expect(fresh_page.get_by_role("status"), "the sign-in page says why").to_contain_text("password was changed")

    fresh_page.get_by_label("Email address").fill(email)
    fresh_page.get_by_label("Password").fill(PASSWORD)
    fresh_page.get_by_role("button", name="Sign in").click()
    expect(fresh_page.get_by_role("alert"), "the old password no longer works").to_be_visible()
    fresh_page.get_by_label("Password").fill(new_password)
    fresh_page.get_by_role("button", name="Sign in").click()
    wait_for_path(fresh_page, "/account")
    expect(fresh_page.get_by_text("Asha Verma").first, "the saved name is shown").to_be_visible()


def test_a_user_who_is_not_an_administrator_is_turned_away_from_admin(page: Page):
    page.goto("/admin")
    expect(page.get_by_text("This page is for administrators only.")).to_be_visible()
    expect(page.get_by_role("tab")).to_have_count(0)


def test_an_administrator_sees_the_traces_and_the_review_queue(fresh_page: Page):
    from conftest import promote_to_admin, sign_up

    email = f"admin-{int(time.time())}@example.com"
    sign_up(fresh_page, email, redirect="/dashboard")
    promote_to_admin(email)
    fresh_page.goto("/admin")
    expect(fresh_page.get_by_role("link", name="Admin"), "the sidebar shows Admin to administrators").to_be_visible()
    expect(fresh_page.get_by_role("tab", name="Review queue")).to_have_attribute("aria-selected", "true")
    expect(fresh_page.get_by_text(re.compile("Nothing is waiting for review"))).to_be_visible()

    fresh_page.get_by_role("tab", name="Request traces").click()
    traces = fresh_page.locator("button").filter(has_text=re.compile(r"model calls"))
    expect(traces.first, "the earlier chats left traces").to_be_visible()
    traces.first.click()
    expect(fresh_page.get_by_text(re.compile(r"^Steps \(\d+\)$")), "the opened trace scrolls into view").to_be_in_viewport()


def test_after_logging_out_pages_ask_to_sign_in(page: Page):
    page.goto("/dashboard")
    page.get_by_role("button", name="Log out").click()
    wait_for_path(page, "/login")
    page.goto("/dashboard")
    expect(page.get_by_role("link", name="Sign in", exact=True).last).to_be_visible()
    expect(page.get_by_text("University of Toronto")).to_have_count(0)
