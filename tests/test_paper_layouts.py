"""Question-paper reading on realistic layouts: table PDFs (cells on their own lines) with CO / BL / marks columns,
sub-parts and OR rows; a marks-only table; no marks; plain lines with [2M] / (3 Marks) / 5M; inline "CO1 L1 2";
roman sub-parts; Word; a scanned PDF (no text). Offline: no server, no database.

    python tests/test_paper_layouts.py
"""
import io, sys
sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parents[1]))
import os; os.environ["OBE_AUTOMATION"]="0"
from reportlab.lib.pagesizes import A4
from reportlab.platypus import SimpleDocTemplate, Table, Paragraph
from reportlab.lib.styles import getSampleStyleSheet
from backend.app.obe import autodraft as A, syllabus as S
st=getSampleStyleSheet()["Normal"]
def table_pdf(rows):
    buf=io.BytesIO(); SimpleDocTemplate(buf,pagesize=A4).build([Paragraph("MVSR · CIE-1",st), Table([[Paragraph(c,st) for c in r] for r in rows])]); return S.pdf_text(buf.getvalue())
fails=0
def show(name, qs, want):
    global fails
    got=[(q["label"], q["max"], q["co_printed"], q["bloom_printed"]) for q in qs]
    ok = got==want
    fails += not ok
    print(("PASS " if ok else "FAIL ")+name)
    if not ok:
        print("  got ", got); print("  want", want); [print("   ", q) for q in qs]
# 1 table with CO/BL/marks and an OR row
t=table_pdf([["Q.No","Question","CO","BL","Marks"],["1","Define strain energy and state its units.","CO1","L1","2"],
  ["2","Explain the assumptions of the theory of simple bending.","CO2","L2","3"],["3 a)","Calculate the maximum bending stress in the given beam section.","CO3","L3","5"],
  ["b)","Analyse the shear stress distribution across an I-section.","CO3","L4","5"],["","OR","","",""],["4","Design a simply supported steel beam for the given loading.","CO4","L6","10"]])
show("table: CO, BL, marks, sub-parts, OR", A.split_questions(t), [("Q1",2,"CO1","K1"),("Q2",3,"CO2","K2"),("Q3a",5,"CO3","K3"),("Q3b",5,"CO3","K4"),("Q4",10,"CO4","K6")])
# 2 table with marks column only
t=table_pdf([["S.No","Question","Marks"],["1","Define a relation and list its properties.","2"],["2","Explain normalization with an example.","3"],["3","Write SQL queries for the given schema.","5"]])
show("table: marks column only", A.split_questions(t), [("Q1",2,None,None),("Q2",3,None,None),("Q3",5,None,None)])
# 3 table without marks (numbers then text)
t=table_pdf([["Q.No","Question"],["1","Define a relation."],["2","Explain normalization in detail."],["3","Write SQL queries for the schema."]])
show("table: no marks column", A.split_questions(t), [("Q1",None,None,None),("Q2",None,None,None),("Q3",None,None,None)])
# 3b marks before CO / BL columns, CO / BL filled only on some rows (a marks "2" right after Q1 is not question 2)
t=table_pdf([["Q.No","Question","Marks","CO","BL"],["1","Define material handling and list four principles.","2","CO1","L1"],
  ["2","Classify conveyors used on construction sites.","2","",""],["3","State the factors in selecting a hoist.","2","",""],
  ["4(a)","Calculate the power required for a belt conveyor.","6","","L3"],["4(b)","Analyse bottlenecks in batching-plant flow.","4","",""],
  ["5","Design the storage layout for a G+10 residential site.","10","",""]])
show("table: marks, then sparse CO / BL cells", A.split_questions(t), [("Q1",2,"CO1","K1"),("Q2",2,None,None),("Q3",2,None,None),("Q4a",6,None,"K3"),("Q4b",4,None,None),("Q5",10,None,None)])
# 4 plain lines with [2M], (3 Marks), 5M, Q.1, 1(a)
t="""PART A
Q.1 Define a relation and list its properties. [2M]
Q.2 Explain normalization with an example. (3 Marks)
PART B
3(a) Design an ER diagram for a library system. 5M
(b) Analyse the anomalies in the given relation. [5M] (CO3)
4. Write SQL queries to find the second highest salary [5] CO2 [BL3]
"""
show("lines: [2M] (3 Marks) 5M Q.1 1(a) (CO3) [BL3]", A.split_questions(t), [("Q1",2,None,None),("Q2",3,None,None),("Q3a",5,None,None),("Q3b",5,"CO3",None),("Q4",5,"CO2","K3")])
# 5 inline meta columns on one line
t="1. Define a relation. CO1 L1 2\n2. Explain the ACID properties of transactions. CO2 L2 3\n3. Design a normalized schema for a hospital. CO4 L6 10\n"
show("lines: inline 'CO1 L1 2'", A.split_questions(t), [("Q1",2,"CO1","K1"),("Q2",3,"CO2","K2"),("Q3",10,"CO4","K6")])
# 6 roman sub parts
t="1. Answer the following:\n(i) Define stress. [1M]\n(ii) Define strain. [1M]\n2. Explain Hooke's law with a graph. [3M]\n"
show("lines: roman sub-parts", A.split_questions(t), [("Q1i",1,None,None),("Q1ii",1,None,None),("Q2",3,None,None)])
# 7 docx
from docx import Document
d=Document(); [d.add_paragraph(x) for x in ["CIE-2","1. Define entropy. [2M]","2. Explain the second law of thermodynamics. [3M]"]]
b=io.BytesIO(); d.save(b)
show("Word document", A.split_questions(A.paper_text(b.getvalue(),"p.docx")), [("Q1",2,None,None),("Q2",3,None,None)])
# 8 scanned (image-only) PDF
from reportlab.pdfgen import canvas
b=io.BytesIO(); c=canvas.Canvas(b); c.rect(50,50,200,200); c.save()
print(("PASS " if A.split_questions(A.paper_text(b.getvalue(),"scan.pdf"))==[] else "FAIL ")+"scanned PDF: no text -> no questions (the API then explains)")
print("FAILS", fails)

sys.exit(1 if fails else 0)
