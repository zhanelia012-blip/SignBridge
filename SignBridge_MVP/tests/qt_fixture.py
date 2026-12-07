"""Release Qt test objects on the GUI thread before Python clears module state."""

from PySide6.QtCore import QCoreApplication, QEvent
from PySide6.QtWidgets import QApplication


def finish_email_test(auth, address="signbridge.fixture@gmail.com"):
    from unittest.mock import patch
    from time import monotonic
    from PySide6.QtTest import QTest
    from signbridge import brevo_mail
    delivery=[]
    page=auth.email_page
    assert auth.pages.currentWidget() is page
    with patch.object(brevo_mail, "status",return_value={"owner":"fixture.owner@gmail.com"}), \
         patch.object(brevo_mail,"send_code",side_effect=lambda to,code: delivery.append((to,code))):
        page.address.setText(address)
        page.send.click()
        until=monotonic()+5
        while not page.check.isEnabled() and monotonic()<until:QTest.qWait(20)
        assert delivery and delivery[0][0]==address and page.check.isEnabled()
        page.code.setText(delivery[0][1])
        page.check.click()


def register_test_profile(auth):
    """Enter via the same sign-up form that a first-time visitor sees."""
    page = auth.password_page
    page.switch.click()
    page.name.setText("Тест профилі")
    page.secret.setText("Сынақ-профилі-823")
    page.confirm.setText(page.secret.text())
    page.submit.click()
    finish_email_test(auth)


def dispose_window(window):
    window.close()
    window.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    QApplication.processEvents()
