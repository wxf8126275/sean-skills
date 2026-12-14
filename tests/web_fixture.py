import os
import shutil


BROWSER = shutil.which(os.environ["SEAN_BROWSER"]) if os.getenv("SEAN_BROWSER") else any(
    shutil.which(name) for name in ("google-chrome", "chromium", "chromium-browser", "chrome", "msedge",
                                    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")
)
BOOKING_CASE = """window.scenarios = {
  async A1({query, wait, check}) {
    await wait(() => query('#create-form button'));
    if (!query('#field-pet_name')) {
      query('#tabs button:last-child').click();
      await wait(() => query('#field-pet_name'));
    }
    query('#field-pet_name').value = 'Cookie';
    query('#field-owner_phone').value = '555-0100';
    query('#field-appointment_date').value = '2031-01-01';
    query('#field-status').value = 'pending';
    query('#create-form button').click();
    await wait(() => query('#tbody tr'));
    check(query('#tbody td').textContent === 'Cookie', 'booking missing');
  }
};"""


def write_booking_case(root):
    (root / "tests/acceptance.js").write_text(BOOKING_CASE, encoding="utf-8")
