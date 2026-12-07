"""Small helper: python word_to_pdf.py input.docx output.pdf (needs Microsoft Word)."""

import sys

import win32com.client

# A separate, hidden Word, so documents you have open are not touched
word = win32com.client.DispatchEx("Word.Application")
try:
    word.Visible = False
    word.DisplayAlerts = 0
    word.AutomationSecurity = 3  # never run macros
    document = word.Documents.Open(sys.argv[1], ReadOnly=True, AddToRecentFiles=False)
    try:
        document.ExportAsFixedFormat(sys.argv[2], 17)  # 17 means PDF
    finally:
        document.Close(False)
finally:
    word.Quit()
