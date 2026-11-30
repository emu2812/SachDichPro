"""FIXS-5: fixture Office "kieu that" (dung nhu Excel / Word / PowerPoint sinh ra, theo ECMA-376)
cho kiem dich Office giu du doi tuong. Tu tao, KHONG dung du lieu nguoi dung.

  python tests/office_real_fixtures.py <thu_muc>     -> real.xlsx, real.docx, real.pptx

XLSX (viet XML tay, bo cuc phan giong Excel 365): 2 sheet; cong thuc SUM / tham chieu sheet khac /
IF voi chuoi (gia tri cache t="str"); so dinh dang %, ngay, tien; o gop; dinh dang co dieu kien;
kiem tra du lieu (danh sach + loi nhac); ten dinh nghia; khung chu xdr:sp (txBody tieng Anh);
anh PNG xdr:pic; bieu do cot co tieu de + tieu de truc (strRef/numRef + cache); binh luan cu
(comments + vmlDrawing) + binh luan luong (threadedComment + persons); dau/chan trang co &P.
DOCX (python-docx + chen XML): khung chu wps trong mc:AlternateContent + VML fallback; hinh
(anh trong dong + hinh oval neo); bieu do (chart + workbook nhung); SmartArt (5 phan);
binh luan; chu thich cuoi trang (tham chieu GIUA cau); header/footer co truong PAGE / NUMPAGES ("Page X of Y");
lien ket GIUA cau;
bang co o gop; truong TOC (sdt, hyperlink + PAGEREF) + tieu de co bookmark; tham chieu cheo PAGEREF.
PPTX (python-pptx + chen XML): khung chu (co ngat dong a:br + truong so trang a:fld); bang (o gop); bieu do;
anh; ghi chu; binh luan (cu + tac gia). Khung chu XLSX co ngat dong a:br + chu dam dau doan.
"""
import io
import os
import sys
import zipfile

from lxml import etree

RT = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
PKG_RT = "http://schemas.openxmlformats.org/package/2006/relationships"


def png_bytes(seed=3, w=96, h=64):
    from PIL import Image

    im = Image.new("RGB", (w, h), (230, 230, 240))
    for x in range(0, w, 2):
        for y in range(0, h, 2):
            im.putpixel((x, y), ((x * seed * 5) % 255, (y * 9) % 255, (x + y) % 255))
    b = io.BytesIO()
    im.save(b, "PNG")
    return b.getvalue()


def _x(s):
    return ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\r\n' + s).encode("utf-8")


def _write_zip(path, parts):
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        # [Content_Types].xml dau tien nhu Office
        z.writestr("[Content_Types].xml", parts.pop("[Content_Types].xml"))
        for n, d in parts.items():
            z.writestr(n, d)


# ============================================================================ XLSX
NS_S = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
NS_X14AC = "http://schemas.microsoft.com/office/spreadsheetml/2009/9/ac"
NS_MC = "http://schemas.openxmlformats.org/markup-compatibility/2006"


def chart_space_xml(title, cat_title, val_title, cat_ref, val_ref, ser_ref, ser_name, cats, vals, ext_rid=None):
    pts_c = "".join(f'<c:pt idx="{i}"><c:v>{c}</c:v></c:pt>' for i, c in enumerate(cats))
    pts_v = "".join(f'<c:pt idx="{i}"><c:v>{v}</c:v></c:pt>' for i, v in enumerate(vals))

    def rich(t, rot=None):
        bp = f'<a:bodyPr rot="{rot}" vert="horz"/>' if rot else "<a:bodyPr/>"
        return (f'<c:tx><c:rich>{bp}<a:lstStyle/><a:p><a:pPr><a:defRPr sz="1200" b="1"/></a:pPr>'
                f'<a:r><a:rPr lang="en-US"/><a:t>{t}</a:t></a:r></a:p></c:rich></c:tx>')

    ext = f'<c:externalData r:id="{ext_rid}"><c:autoUpdate val="0"/></c:externalData>' if ext_rid else ""
    return _x(
        '<c:chartSpace xmlns:c="http://schemas.openxmlformats.org/drawingml/2006/chart" '
        'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
        f'xmlns:r="{RT}"><c:date1904 val="0"/><c:lang val="en-US"/><c:roundedCorners val="0"/>'
        f'<c:chart><c:title>{rich(title)}<c:overlay val="0"/></c:title><c:autoTitleDeleted val="0"/>'
        '<c:plotArea><c:layout/><c:barChart><c:barDir val="col"/><c:grouping val="clustered"/><c:varyColors val="0"/>'
        f'<c:ser><c:idx val="0"/><c:order val="0"/><c:tx><c:strRef><c:f>{ser_ref}</c:f><c:strCache><c:ptCount val="1"/>'
        f'<c:pt idx="0"><c:v>{ser_name}</c:v></c:pt></c:strCache></c:strRef></c:tx>'
        '<c:spPr><a:solidFill><a:srgbClr val="4472C4"/></a:solidFill></c:spPr><c:invertIfNegative val="0"/>'
        f'<c:cat><c:strRef><c:f>{cat_ref}</c:f><c:strCache><c:ptCount val="{len(cats)}"/>{pts_c}</c:strCache></c:strRef></c:cat>'
        f'<c:val><c:numRef><c:f>{val_ref}</c:f><c:numCache><c:formatCode>General</c:formatCode><c:ptCount val="{len(vals)}"/>'
        f'{pts_v}</c:numCache></c:numRef></c:val></c:ser><c:gapWidth val="219"/><c:overlap val="-27"/>'
        '<c:axId val="500100"/><c:axId val="500200"/></c:barChart>'
        f'<c:catAx><c:axId val="500100"/><c:scaling><c:orientation val="minMax"/></c:scaling><c:delete val="0"/>'
        f'<c:axPos val="b"/><c:title>{rich(cat_title)}<c:overlay val="0"/></c:title><c:numFmt formatCode="General" sourceLinked="1"/>'
        '<c:majorTickMark val="none"/><c:minorTickMark val="none"/><c:tickLblPos val="nextTo"/><c:crossAx val="500200"/>'
        '<c:crosses val="autoZero"/><c:auto val="1"/><c:lblAlgn val="ctr"/><c:lblOffset val="100"/><c:noMultiLvlLbl val="0"/></c:catAx>'
        '<c:valAx><c:axId val="500200"/><c:scaling><c:orientation val="minMax"/></c:scaling><c:delete val="0"/><c:axPos val="l"/>'
        f'<c:majorGridlines/><c:title>{rich(val_title, "-5400000")}<c:overlay val="0"/></c:title>'
        '<c:numFmt formatCode="General" sourceLinked="1"/><c:majorTickMark val="none"/><c:minorTickMark val="none"/>'
        '<c:tickLblPos val="nextTo"/><c:crossAx val="500100"/><c:crosses val="autoZero"/><c:crossBetween val="between"/></c:valAx>'
        '</c:plotArea><c:legend><c:legendPos val="b"/><c:overlay val="0"/></c:legend><c:plotVisOnly val="1"/>'
        f'<c:dispBlanksAs val="gap"/></c:chart>{ext}</c:chartSpace>'
    )


def make_xlsx(path):
    strings = ["Patient", "Drug", "Dose (mg)", "Change", "Start date", "Cost", "Status",
               "Nguyen Van A", "Amoxicillin", "Tran Thi B", "Paracetamol", "Le Van C", "Ibuprofen",
               "Total", "Monthly summary of the ward", "Reference values", "Normal range", "Upper limit",
               "Notes: check renal function before the next dose."]
    sidx = {s: i for i, s in enumerate(strings)}
    sst = "".join(f"<si><t>{s}</t></si>" for s in strings[:-1])
    # chuoi co dinh dang giau (2 run) nhu Excel ghi
    sst += ('<si><r><rPr><b/><sz val="11"/><color theme="1"/><rFont val="Calibri"/><family val="2"/><scheme val="minor"/></rPr>'
            '<t xml:space="preserve">Notes: </t></r><r><rPr><sz val="11"/><color theme="1"/><rFont val="Calibri"/><family val="2"/>'
            '<scheme val="minor"/></rPr><t>check renal function before the next dose.</t></r></si>')
    n = len(strings)

    def s(ref, txt, st=0):
        return f'<c r="{ref}" s="{st}" t="s"><v>{sidx[txt]}</v></c>'

    def num(ref, v, st=0):
        return f'<c r="{ref}" s="{st}"><v>{v}</v></c>'

    rows = [
        f'<row r="1" spans="1:7" ht="21" customHeight="1">{s("A1", "Monthly summary of the ward", 5)}'
        '<c r="B1" s="5"/><c r="C1" s="5"/><c r="D1" s="5"/></row>',
        f'<row r="2" spans="1:7">{s("A2", "Patient", 6)}{s("B2", "Drug", 6)}{s("C2", "Dose (mg)", 6)}{s("D2", "Change", 6)}'
        f'{s("E2", "Start date", 6)}{s("F2", "Cost", 6)}{s("G2", "Status", 6)}</row>',
    ]
    data = [("Nguyen Van A", "Amoxicillin", 500, 0.125, 45627, 125000.5),
            ("Tran Thi B", "Paracetamol", 1000, -0.05, 45628, 98000),
            ("Le Van C", "Ibuprofen", 400, 0.3, 45630, 210500.75)]
    for i, (pt, dr, dose, ch, dt, cost) in enumerate(data):
        r = 3 + i
        cached = "High" if dose > 450 else "Low"
        rows.append(
            f'<row r="{r}" spans="1:7">{s(f"A{r}", pt)}{s(f"B{r}", dr)}{num(f"C{r}", dose, 1)}{num(f"D{r}", ch, 2)}'
            f'{num(f"E{r}", dt, 3)}{num(f"F{r}", cost, 4)}'
            f'<c r="G{r}" t="str"><f>IF(C{r}&gt;Sheet2!$B$3,"High","Low")</f><v>{cached}</v></c></row>'
        )
    rows.append(
        f'<row r="6" spans="1:7">{s("A6", "Total", 6)}<c r="C6" s="1"><f>SUM(C3:C5)</f><v>1900</v></c>'
        '<c r="D6" s="2"><f>AVERAGE(D3:D5)</f><v>0.125</v></c><c r="F6" s="4"><f>SUM(F3:F5)</f><v>433501.25</v></c>'
        '<c r="G6"><f>COUNTIF(G3:G5,"High")</f><v>2</v></c></row>'
    )
    rows.append(f'<row r="8" spans="1:7">{s("A8", "Notes: check renal function before the next dose.")}'
                f'<c r="B8" s="0" t="s"><v>{n - 1}</v></c></row>')
    sheet1 = _x(
        f'<worksheet xmlns="{NS_S}" xmlns:r="{RT}" xmlns:mc="{NS_MC}" mc:Ignorable="x14ac xr xr2 xr3" '
        f'xmlns:x14ac="{NS_X14AC}" xmlns:xr="http://schemas.microsoft.com/office/spreadsheetml/2014/revision" '
        'xmlns:xr2="http://schemas.microsoft.com/office/spreadsheetml/2015/revision2" '
        'xmlns:xr3="http://schemas.microsoft.com/office/spreadsheetml/2016/revision3" '
        'xr:uid="{00000000-0001-0000-0000-000000000000}">'
        '<dimension ref="A1:G8"/><sheetViews><sheetView tabSelected="1" workbookViewId="0">'
        '<selection activeCell="A1" sqref="A1"/></sheetView></sheetViews>'
        '<sheetFormatPr defaultRowHeight="15" x14ac:dyDescent="0.25"/>'
        '<cols><col min="1" max="1" width="18.7109375" customWidth="1"/><col min="2" max="2" width="14.28515625" customWidth="1"/>'
        '<col min="5" max="5" width="12.7109375" customWidth="1"/><col min="6" max="6" width="14.7109375" customWidth="1"/></cols>'
        f'<sheetData>{"".join(rows)}</sheetData>'
        '<mergeCells count="2"><mergeCell ref="A1:D1"/><mergeCell ref="B8:G8"/></mergeCells>'
        '<conditionalFormatting sqref="C3:C5"><cfRule type="cellIs" dxfId="0" priority="1" operator="greaterThan">'
        '<formula>450</formula></cfRule></conditionalFormatting>'
        '<dataValidations count="1"><dataValidation type="list" allowBlank="1" showInputMessage="1" showErrorMessage="1" '
        'errorTitle="Invalid drug" error="Choose a drug from the list" promptTitle="Drug" prompt="Pick one drug" sqref="B3:B5">'
        '<formula1>Sheet2!$A$6:$A$8</formula1></dataValidation></dataValidations>'
        '<pageMargins left="0.7" right="0.7" top="0.75" bottom="0.75" header="0.3" footer="0.3"/>'
        '<pageSetup paperSize="9" orientation="landscape" r:id="rId1"/>'
        '<headerFooter><oddHeader>&amp;C&amp;"Calibri,Bold"Ward report</oddHeader><oddFooter>&amp;LPage &amp;P of &amp;N&amp;RPrinted &amp;D</oddFooter></headerFooter>'
        '<drawing r:id="rId2"/><legacyDrawing r:id="rId3"/></worksheet>'
    )
    sheet2 = _x(
        f'<worksheet xmlns="{NS_S}" xmlns:r="{RT}"><dimension ref="A1:B8"/><sheetViews><sheetView workbookViewId="0"/></sheetViews>'
        '<sheetFormatPr defaultRowHeight="15"/><sheetData>'
        f'<row r="1">{s("A1", "Reference values", 6)}</row>'
        f'<row r="2">{s("A2", "Normal range")}<c r="B2" s="1"><v>250</v></c></row>'
        f'<row r="3">{s("A3", "Upper limit")}<c r="B3" s="1"><v>450</v></c></row>'
        f'<row r="4">{s("A4", "Total")}<c r="B4" s="4"><f>Sheet1!F6*1.1</f><v>476851.375</v></c></row>'
        f'<row r="6">{s("A6", "Amoxicillin")}</row><row r="7">{s("A7", "Paracetamol")}</row><row r="8">{s("A8", "Ibuprofen")}</row>'
        '</sheetData><pageMargins left="0.7" right="0.7" top="0.75" bottom="0.75" header="0.3" footer="0.3"/></worksheet>'
    )
    workbook = _x(
        f'<workbook xmlns="{NS_S}" xmlns:r="{RT}"><fileVersion appName="xl" lastEdited="7" lowestEdited="7" rupBuild="27425"/>'
        '<workbookPr defaultThemeVersion="202300"/><bookViews><workbookView xWindow="-120" yWindow="-120" windowWidth="29040" '
        'windowHeight="15720"/></bookViews><sheets><sheet name="Sheet1" sheetId="1" r:id="rId1"/>'
        '<sheet name="Sheet2" sheetId="2" r:id="rId2"/></sheets>'
        '<definedNames><definedName name="_xlnm.Print_Area" localSheetId="0">Sheet1!$A$1:$G$8</definedName>'
        '<definedName name="DrugList">Sheet2!$A$6:$A$8</definedName><definedName name="UpperLimit">Sheet2!$B$3</definedName></definedNames>'
        '<calcPr calcId="191029"/></workbook>'
    )
    styles = _x(
        f'<styleSheet xmlns="{NS_S}"><numFmts count="1"><numFmt numFmtId="164" formatCode="#,##0.00\\ &quot;₫&quot;"/></numFmts>'
        '<fonts count="2"><font><sz val="11"/><color theme="1"/><name val="Calibri"/><family val="2"/><scheme val="minor"/></font>'
        '<font><b/><sz val="14"/><color theme="1"/><name val="Calibri"/><family val="2"/><scheme val="minor"/></font></fonts>'
        '<fills count="3"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill>'
        '<fill><patternFill patternType="solid"><fgColor rgb="FFDDEBF7"/><bgColor indexed="64"/></patternFill></fill></fills>'
        '<borders count="2"><border><left/><right/><top/><bottom/><diagonal/></border>'
        '<border><left style="thin"><color indexed="64"/></left><right style="thin"><color indexed="64"/></right>'
        '<top style="thin"><color indexed="64"/></top><bottom style="thin"><color indexed="64"/></bottom><diagonal/></border></borders>'
        '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'
        '<cellXfs count="7"><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>'
        '<xf numFmtId="3" fontId="0" fillId="0" borderId="1" xfId="0" applyNumberFormat="1" applyBorder="1"/>'
        '<xf numFmtId="10" fontId="0" fillId="0" borderId="1" xfId="0" applyNumberFormat="1" applyBorder="1"/>'
        '<xf numFmtId="14" fontId="0" fillId="0" borderId="1" xfId="0" applyNumberFormat="1" applyBorder="1"/>'
        '<xf numFmtId="164" fontId="0" fillId="0" borderId="1" xfId="0" applyNumberFormat="1" applyBorder="1"/>'
        '<xf numFmtId="0" fontId="1" fillId="0" borderId="0" xfId="0" applyFont="1" applyAlignment="1">'
        '<alignment horizontal="center"/></xf>'
        '<xf numFmtId="0" fontId="0" fillId="2" borderId="1" xfId="0" applyFill="1" applyBorder="1"/></cellXfs>'
        '<cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles>'
        '<dxfs count="1"><dxf><font><color rgb="FF9C0006"/></font><fill><patternFill><bgColor rgb="FFFFC7CE"/></patternFill></fill></dxf></dxfs>'
        '<tableStyles count="0" defaultTableStyle="TableStyleMedium2" defaultPivotStyle="PivotStyleLight16"/></styleSheet>'
    )
    A = "http://schemas.openxmlformats.org/drawingml/2006/main"
    drawing = _x(
        '<xdr:wsDr xmlns:xdr="http://schemas.openxmlformats.org/drawingml/2006/spreadsheetDrawing" '
        f'xmlns:a="{A}" xmlns:r="{RT}" xmlns:c="http://schemas.openxmlformats.org/drawingml/2006/chart">'
        # khung chu (Insert > Text Box)
        '<xdr:twoCellAnchor><xdr:from><xdr:col>8</xdr:col><xdr:colOff>123825</xdr:colOff><xdr:row>1</xdr:row><xdr:rowOff>47625</xdr:rowOff></xdr:from>'
        '<xdr:to><xdr:col>12</xdr:col><xdr:colOff>333375</xdr:colOff><xdr:row>5</xdr:row><xdr:rowOff>85725</xdr:rowOff></xdr:to>'
        '<xdr:sp macro="" textlink=""><xdr:nvSpPr><xdr:cNvPr id="2" name="TextBox 1"/><xdr:cNvSpPr txBox="1"/></xdr:nvSpPr>'
        '<xdr:spPr><a:xfrm><a:off x="5000625" y="238125"/><a:ext cx="2647950" cy="800100"/></a:xfrm><a:prstGeom prst="rect"><a:avLst/></a:prstGeom>'
        '<a:solidFill><a:schemeClr val="lt1"/></a:solidFill><a:ln w="9525" cmpd="sng"><a:solidFill><a:schemeClr val="lt1"><a:shade val="50000"/>'
        '</a:schemeClr></a:solidFill></a:ln></xdr:spPr><xdr:style><a:lnRef idx="0"><a:scrgbClr r="0" g="0" b="0"/></a:lnRef>'
        '<a:fillRef idx="0"><a:scrgbClr r="0" g="0" b="0"/></a:fillRef><a:effectRef idx="0"><a:scrgbClr r="0" g="0" b="0"/></a:effectRef>'
        '<a:fontRef idx="minor"><a:schemeClr val="dk1"/></a:fontRef></xdr:style>'
        '<xdr:txBody><a:bodyPr vertOverflow="clip" horzOverflow="clip" wrap="square" rtlCol="0" anchor="t"/><a:lstStyle/>'
        '<a:p><a:r><a:rPr lang="en-US" sz="1100" b="1"/><a:t>Warning:</a:t></a:r><a:r><a:rPr lang="en-US" sz="1100"/>'
        '<a:t xml:space="preserve"> reduce the dose in renal failure.</a:t></a:r></a:p>'
        '<a:p><a:r><a:rPr lang="en-US" sz="1100"/><a:t>Monitor the creatinine level weekly.</a:t></a:r><a:br><a:rPr lang="en-US" sz="1100"/></a:br>'
        '<a:r><a:rPr lang="en-US" sz="1100"/><a:t>Call the pharmacist if it rises.</a:t></a:r></a:p></xdr:txBody></xdr:sp>'
        '<xdr:clientData/></xdr:twoCellAnchor>'
        # anh PNG
        '<xdr:twoCellAnchor editAs="oneCell"><xdr:from><xdr:col>8</xdr:col><xdr:colOff>0</xdr:colOff><xdr:row>7</xdr:row><xdr:rowOff>0</xdr:rowOff></xdr:from>'
        '<xdr:to><xdr:col>9</xdr:col><xdr:colOff>304800</xdr:colOff><xdr:row>10</xdr:row><xdr:rowOff>66675</xdr:rowOff></xdr:to>'
        '<xdr:pic><xdr:nvPicPr><xdr:cNvPr id="3" name="Picture 2" descr="Ward logo"/><xdr:cNvPicPr><a:picLocks noChangeAspect="1"/></xdr:cNvPicPr></xdr:nvPicPr>'
        '<xdr:blipFill><a:blip r:embed="rId1"/><a:stretch><a:fillRect/></a:stretch></xdr:blipFill>'
        '<xdr:spPr><a:xfrm><a:off x="4876800" y="1333500"/><a:ext cx="914400" cy="609600"/></a:xfrm><a:prstGeom prst="rect"><a:avLst/></a:prstGeom></xdr:spPr>'
        '</xdr:pic><xdr:clientData/></xdr:twoCellAnchor>'
        # bieu do cot
        '<xdr:twoCellAnchor><xdr:from><xdr:col>0</xdr:col><xdr:colOff>0</xdr:colOff><xdr:row>10</xdr:row><xdr:rowOff>0</xdr:rowOff></xdr:from>'
        '<xdr:to><xdr:col>7</xdr:col><xdr:colOff>0</xdr:colOff><xdr:row>25</xdr:row><xdr:rowOff>0</xdr:rowOff></xdr:to>'
        '<xdr:graphicFrame macro=""><xdr:nvGraphicFramePr><xdr:cNvPr id="4" name="Chart 3"/><xdr:cNvGraphicFramePr/></xdr:nvGraphicFramePr>'
        '<xdr:xfrm><a:off x="0" y="0"/><a:ext cx="0" cy="0"/></xdr:xfrm><a:graphic><a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/chart">'
        '<c:chart r:id="rId2"/></a:graphicData></a:graphic></xdr:graphicFrame><xdr:clientData/></xdr:twoCellAnchor>'
        # hinh oval khong chu
        '<xdr:twoCellAnchor><xdr:from><xdr:col>13</xdr:col><xdr:colOff>0</xdr:colOff><xdr:row>1</xdr:row><xdr:rowOff>0</xdr:rowOff></xdr:from>'
        '<xdr:to><xdr:col>14</xdr:col><xdr:colOff>200000</xdr:colOff><xdr:row>3</xdr:row><xdr:rowOff>0</xdr:rowOff></xdr:to>'
        '<xdr:sp macro="" textlink=""><xdr:nvSpPr><xdr:cNvPr id="5" name="Oval 4"/><xdr:cNvSpPr/></xdr:nvSpPr>'
        '<xdr:spPr><a:xfrm><a:off x="8000000" y="190500"/><a:ext cx="809600" cy="381000"/></a:xfrm><a:prstGeom prst="ellipse"><a:avLst/></a:prstGeom></xdr:spPr>'
        '</xdr:sp><xdr:clientData/></xdr:twoCellAnchor>'
        '</xdr:wsDr>'
    )
    chart = chart_space_xml("Dose by patient", "Patient", "Dose (mg)", "Sheet1!$A$3:$A$5", "Sheet1!$C$3:$C$5", "Sheet1!$C$2",
                            "Dose (mg)", ["Nguyen Van A", "Tran Thi B", "Le Van C"], [500, 1000, 400])
    comments = _x(
        f'<comments xmlns="{NS_S}" xmlns:mc="{NS_MC}" mc:Ignorable="xr" xmlns:xr="http://schemas.microsoft.com/office/spreadsheetml/2014/revision">'
        '<authors><author>tc={6A1F0C2B-1111-4A2B-9C3D-000000000001}</author><author>Pharmacist</author></authors><commentList>'
        '<comment ref="C4" authorId="0" shapeId="0" xr:uid="{6A1F0C2B-1111-4A2B-9C3D-000000000001}"><text><t>[Threaded comment]\n\n'
        'Your version of Excel allows you to read this threaded comment; however, any edits to it will get removed if the file is '
        'opened in a newer version of Excel. Learn more: https://go.microsoft.com/fwlink/?linkid=870924\n\nComment:\n    '
        'Confirm the maximum daily dose with the doctor.</t></text></comment>'
        '<comment ref="B3" authorId="1" shapeId="0"><text><r><rPr><b/><sz val="9"/><color indexed="81"/><rFont val="Tahoma"/>'
        '<family val="2"/></rPr><t>Pharmacist:</t></r><r><rPr><sz val="9"/><color indexed="81"/><rFont val="Tahoma"/><family val="2"/></rPr>'
        '<t xml:space="preserve">\nPatient is allergic to penicillin.</t></r></text></comment></commentList></comments>'
    )

    def vshape(sid, row, col):
        return (f'<v:shape id="_x0000_s{sid}" type="#_x0000_t202" style="position:absolute;margin-left:107.25pt;margin-top:1.5pt;'
                'width:108pt;height:59.25pt;z-index:1;visibility:hidden" fillcolor="#ffffe1" o:insetmode="auto">'
                '<v:fill color2="#ffffe1"/><v:shadow on="t" color="black" obscured="t"/><v:path o:connecttype="none"/>'
                '<v:textbox style="mso-direction-alt:auto"><div style="text-align:left"></div></v:textbox>'
                '<x:ClientData ObjectType="Note"><x:MoveWithCells/><x:SizeWithCells/>'
                f'<x:Anchor>3, 15, 1, 2, 5, 15, 5, 3</x:Anchor><x:AutoFill>False</x:AutoFill><x:Row>{row}</x:Row>'
                f'<x:Column>{col}</x:Column></x:ClientData></v:shape>')

    vml = ('<xml xmlns:v="urn:schemas-microsoft-com:vml" xmlns:o="urn:schemas-microsoft-com:office:office" '
           'xmlns:x="urn:schemas-microsoft-com:office:excel">\r\n <o:shapelayout v:ext="edit">\r\n  <o:idmap v:ext="edit" data="1"/>\r\n'
           ' </o:shapelayout><v:shapetype id="_x0000_t202" coordsize="21600,21600" o:spt="202" path="m,l,21600r21600,l21600,xe">\r\n'
           '  <v:stroke joinstyle="miter"/>\r\n  <v:path gradientshapeok="t" o:connecttype="rect"/>\r\n </v:shapetype>'
           + vshape(1025, 3, 2) + vshape(1026, 2, 1) + "</xml>").encode("utf-8")
    threaded = _x(
        '<ThreadedComments xmlns="http://schemas.microsoft.com/office/spreadsheetml/2018/threadedcomments" '
        f'xmlns:x="{NS_S}"><threadedComment ref="C4" dT="2026-11-20T08:15:00.00" '
        'personId="{0F1E2D3C-4B5A-6978-8796-A5B4C3D2E1F0}" id="{6A1F0C2B-1111-4A2B-9C3D-000000000001}">'
        '<text>Confirm the maximum daily dose with the doctor.</text></threadedComment>'
        '<threadedComment ref="C4" dT="2026-11-20T09:00:00.00" personId="{0F1E2D3C-4B5A-6978-8796-A5B4C3D2E1F0}" '
        'id="{6A1F0C2B-1111-4A2B-9C3D-000000000002}" parentId="{6A1F0C2B-1111-4A2B-9C3D-000000000001}">'
        '<text>The doctor approved this dose.</text></threadedComment></ThreadedComments>'
    )
    persons = _x(
        '<personList xmlns="http://schemas.microsoft.com/office/spreadsheetml/2018/threadedcomments" '
        f'xmlns:x="{NS_S}"><person displayName="Ward Nurse" id="{{0F1E2D3C-4B5A-6978-8796-A5B4C3D2E1F0}}" '
        'userId="Ward Nurse" providerId="None"/></personList>'
    )
    printer = b"\x00" * 64  # pageSetup r:id -> printerSettings (nhi phan nhu Excel)
    parts = {
        "[Content_Types].xml": _x(
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="bin" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.printerSettings"/>'
            '<Default Extension="png" ContentType="image/png"/>'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="vml" ContentType="application/vnd.openxmlformats-officedocument.vmlDrawing"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'
            '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
            '<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
            '<Override PartName="/xl/worksheets/sheet2.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
            '<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>'
            '<Override PartName="/xl/sharedStrings.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sharedStrings+xml"/>'
            '<Override PartName="/xl/drawings/drawing1.xml" ContentType="application/vnd.openxmlformats-officedocument.drawing+xml"/>'
            '<Override PartName="/xl/charts/chart1.xml" ContentType="application/vnd.openxmlformats-officedocument.drawingml.chart+xml"/>'
            '<Override PartName="/xl/comments1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.comments+xml"/>'
            '<Override PartName="/xl/threadedComments/threadedComment1.xml" ContentType="application/vnd.ms-excel.threadedcomments+xml"/>'
            '<Override PartName="/xl/persons/person.xml" ContentType="application/vnd.ms-excel.person+xml"/>'
            '<Override PartName="/docProps/core.xml" ContentType="application/vnd.openxmlformats-package.core-properties+xml"/>'
            '<Override PartName="/docProps/app.xml" ContentType="application/vnd.openxmlformats-officedocument.extended-properties+xml"/>'
            '</Types>'),
        "_rels/.rels": _x(
            f'<Relationships xmlns="{PKG_RT}"><Relationship Id="rId3" Type="{RT}/extended-properties" Target="docProps/app.xml"/>'
            '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/package/2006/relationships/metadata/core-properties" '
            f'Target="docProps/core.xml"/><Relationship Id="rId1" Type="{RT}/officeDocument" Target="xl/workbook.xml"/></Relationships>'),
        "docProps/app.xml": _x(
            '<Properties xmlns="http://schemas.openxmlformats.org/officeDocument/2006/extended-properties" '
            'xmlns:vt="http://schemas.openxmlformats.org/officeDocument/2006/docPropsVTypes"><Application>Microsoft Excel</Application>'
            '<DocSecurity>0</DocSecurity><ScaleCrop>false</ScaleCrop><AppVersion>16.0300</AppVersion></Properties>'),
        "docProps/core.xml": _x(
            '<cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties" '
            'xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:dcterms="http://purl.org/dc/terms/" '
            'xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"><dc:creator>FIXS fixture</dc:creator>'
            '<dcterms:created xsi:type="dcterms:W3CDTF">2026-11-29T00:00:00Z</dcterms:created></cp:coreProperties>'),
        "xl/workbook.xml": workbook,
        "xl/_rels/workbook.xml.rels": _x(
            f'<Relationships xmlns="{PKG_RT}"><Relationship Id="rId3" Type="{RT}/styles" Target="styles.xml"/>'
            f'<Relationship Id="rId2" Type="{RT}/worksheet" Target="worksheets/sheet2.xml"/>'
            f'<Relationship Id="rId1" Type="{RT}/worksheet" Target="worksheets/sheet1.xml"/>'
            f'<Relationship Id="rId4" Type="{RT}/sharedStrings" Target="sharedStrings.xml"/>'
            '<Relationship Id="rId5" Type="http://schemas.microsoft.com/office/2017/10/relationships/person" Target="persons/person.xml"/>'
            '</Relationships>'),
        "xl/worksheets/sheet1.xml": sheet1,
        "xl/worksheets/sheet2.xml": sheet2,
        "xl/worksheets/_rels/sheet1.xml.rels": _x(
            f'<Relationships xmlns="{PKG_RT}"><Relationship Id="rId1" Type="{RT}/printerSettings" Target="../printerSettings/printerSettings1.bin"/>'
            f'<Relationship Id="rId2" Type="{RT}/drawing" Target="../drawings/drawing1.xml"/>'
            f'<Relationship Id="rId3" Type="{RT}/vmlDrawing" Target="../drawings/vmlDrawing1.vml"/>'
            f'<Relationship Id="rId4" Type="{RT}/comments" Target="../comments1.xml"/>'
            '<Relationship Id="rId5" Type="http://schemas.microsoft.com/office/2017/10/relationships/threadedComment" '
            'Target="../threadedComments/threadedComment1.xml"/></Relationships>'),
        "xl/printerSettings/printerSettings1.bin": printer,
        "xl/sharedStrings.xml": _x(f'<sst xmlns="{NS_S}" count="{n + 12}" uniqueCount="{n}">{sst}</sst>'),
        "xl/styles.xml": styles,
        "xl/drawings/drawing1.xml": drawing,
        "xl/drawings/_rels/drawing1.xml.rels": _x(
            f'<Relationships xmlns="{PKG_RT}"><Relationship Id="rId2" Type="{RT}/chart" Target="../charts/chart1.xml"/>'
            f'<Relationship Id="rId1" Type="{RT}/image" Target="../media/image1.png"/></Relationships>'),
        "xl/media/image1.png": png_bytes(3),
        "xl/charts/chart1.xml": chart,
        "xl/comments1.xml": comments,
        "xl/drawings/vmlDrawing1.vml": vml,
        "xl/threadedComments/threadedComment1.xml": threaded,
        "xl/persons/person.xml": persons,
    }
    _write_zip(path, parts)


# ============================================================================ DOCX
W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
DOCX_NS = {
    "w": W, "r": RT, "a": "http://schemas.openxmlformats.org/drawingml/2006/main",
    "wp": "http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing",
    "wps": "http://schemas.microsoft.com/office/word/2010/wordprocessingShape",
    "wp14": "http://schemas.microsoft.com/office/word/2010/wordprocessingDrawing",
    "mc": NS_MC, "v": "urn:schemas-microsoft-com:vml", "o": "urn:schemas-microsoft-com:office:office",
    "w10": "urn:schemas-microsoft-com:office:word", "c": "http://schemas.openxmlformats.org/drawingml/2006/chart",
    "dgm": "http://schemas.openxmlformats.org/drawingml/2006/diagram",
    "dsp": "http://schemas.microsoft.com/office/drawing/2008/diagram",
    "w14": "http://schemas.microsoft.com/office/word/2010/wordml",
}
DXMLNS = " ".join(f'xmlns:{k}="{v}"' for k, v in DOCX_NS.items())


def _zpatch(path, add=None, edit=None):
    add, edit = add or {}, edit or {}
    tmp = path + ".z"
    with zipfile.ZipFile(path) as zin, zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as zout:
        for info in zin.infolist():
            data = zin.read(info.filename)
            if info.filename in edit:
                data = edit[info.filename](data)
            zout.writestr(info.filename, data)
        for n, data in add.items():
            zout.writestr(n, data)
    os.replace(tmp, path)


def _add_rels(xml, rels):
    s = "".join(f'<Relationship Id="{i}" Type="{t}" Target="{g}"/>' for i, t, g in rels)
    return xml.replace(b"</Relationships>", s.encode() + b"</Relationships>")


def _add_ct(xml, overrides=(), defaults=()):
    s = "".join(f'<Default Extension="{e}" ContentType="{c}"/>' for e, c in defaults
                if f'Extension="{e}"'.encode() not in xml)
    s += "".join(f'<Override PartName="/{n}" ContentType="{c}"/>' for n, c in overrides)
    return xml.replace(b"</Types>", s.encode() + b"</Types>")


def _smartart_parts(prefix, items):
    """SmartArt kieu Word/PowerPoint: data (dgm:pt doc + node + parTrans/sibTrans) + layout/style/colors
    + ban ve dung san (dsp:drawing) - chu nam o CA data va drawing."""
    pts = ['<dgm:pt modelId="{A0000000-0000-0000-0000-000000000000}" type="doc"><dgm:prSet loTypeId="urn:microsoft.com/office/officeart/2005/8/layout/process1" '
           'loCatId="process" qsTypeId="urn:microsoft.com/office/officeart/2005/8/quickstyle/simple1" qsCatId="simple" '
           'csTypeId="urn:microsoft.com/office/officeart/2005/8/colors/accent1_2" csCatId="accent1" phldr="1"/><dgm:spPr/>'
           '<dgm:t><a:bodyPr/><a:lstStyle/><a:p><a:endParaRPr lang="en-US"/></a:p></dgm:t></dgm:pt>']
    cxn, sps = [], []
    for i, t in enumerate(items, 1):
        mid = f"{{A000000{i}-0000-0000-0000-000000000000}}"
        pts.append(f'<dgm:pt modelId="{mid}"><dgm:prSet phldrT="[Text]"/><dgm:spPr/><dgm:t><a:bodyPr/><a:lstStyle/>'
                   f'<a:p><a:r><a:rPr lang="en-US"/><a:t>{t}</a:t></a:r></a:p></dgm:t></dgm:pt>')
        pts.append(f'<dgm:pt modelId="{{B000000{i}-0000-0000-0000-000000000000}}" type="parTrans" cxnId="{{C000000{i}-0000-0000-0000-000000000000}}">'
                   '<dgm:prSet/><dgm:spPr/><dgm:t><a:bodyPr/><a:lstStyle/><a:p><a:endParaRPr lang="en-US"/></a:p></dgm:t></dgm:pt>')
        cxn.append(f'<dgm:cxn modelId="{{C000000{i}-0000-0000-0000-000000000000}}" srcId="{{A0000000-0000-0000-0000-000000000000}}" '
                   f'destId="{mid}" srcOrd="{i - 1}" destOrd="0" parTransId="{{B000000{i}-0000-0000-0000-000000000000}}"/>')
        sps.append(f'<dsp:sp modelId="{{D000000{i}-0000-0000-0000-000000000000}}"><dsp:nvSpPr><dsp:cNvPr id="0" name=""/><dsp:cNvSpPr/></dsp:nvSpPr>'
                   f'<dsp:spPr><a:xfrm><a:off x="{(i - 1) * 1900000}" y="300000"/><a:ext cx="1600000" cy="960000"/></a:xfrm>'
                   '<a:prstGeom prst="roundRect"><a:avLst/></a:prstGeom></dsp:spPr><dsp:style><a:lnRef idx="2"><a:scrgbClr r="0" g="0" b="0"/></a:lnRef>'
                   '<a:fillRef idx="1"><a:scrgbClr r="0" g="0" b="0"/></a:fillRef><a:effectRef idx="0"><a:scrgbClr r="0" g="0" b="0"/></a:effectRef>'
                   '<a:fontRef idx="minor"><a:schemeClr val="lt1"/></a:fontRef></dsp:style><dsp:txBody><a:bodyPr anchor="ctr"/><a:lstStyle/>'
                   f'<a:p><a:pPr algn="ctr"/><a:r><a:rPr lang="en-US" sz="1800"/><a:t>{t}</a:t></a:r></a:p></dsp:txBody>'
                   f'<dsp:txXfrm><a:off x="{(i - 1) * 1900000 + 28000}" y="328000"/><a:ext cx="1544000" cy="904000"/></dsp:txXfrm></dsp:sp>')
    ns = ('xmlns:dgm="http://schemas.openxmlformats.org/drawingml/2006/diagram" '
          'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
          f'xmlns:r="{RT}" xmlns:dsp="http://schemas.microsoft.com/office/drawing/2008/diagram"')
    data = _x(f'<dgm:dataModel {ns}><dgm:ptLst>{"".join(pts)}</dgm:ptLst><dgm:cxnLst>{"".join(cxn)}</dgm:cxnLst><dgm:bg/><dgm:whole/>'
              '<dgm:extLst><a:ext uri="http://schemas.microsoft.com/office/drawing/2008/diagram">'
              '<dsp:dataModelExt relId="rId99" minVer="http://schemas.openxmlformats.org/drawingml/2006/diagram"/></a:ext></dgm:extLst></dgm:dataModel>')
    drawing = _x(f'<dsp:drawing {ns}><dsp:spTree><dsp:nvGrpSpPr><dsp:cNvPr id="0" name=""/><dsp:cNvGrpSpPr/></dsp:nvGrpSpPr><dsp:grpSpPr/>'
                 f'{"".join(sps)}</dsp:spTree></dsp:drawing>')
    lay = _x(f'<dgm:layoutDef {ns} uniqueId="urn:microsoft.com/office/officeart/2005/8/layout/process1"><dgm:title val=""/>'
             '<dgm:desc val=""/><dgm:catLst><dgm:cat type="process" pri="1000"/></dgm:catLst><dgm:layoutNode name="Name0"/></dgm:layoutDef>')
    qs = _x(f'<dgm:styleDef {ns} uniqueId="urn:microsoft.com/office/officeart/2005/8/quickstyle/simple1"><dgm:title val=""/><dgm:desc val=""/>'
            '<dgm:catLst><dgm:cat type="simple" pri="10100"/></dgm:catLst><dgm:scene3d><a:camera prst="orthographicFront"/>'
            '<a:lightRig rig="threePt" dir="t"/></dgm:scene3d><dgm:styleLbl name="node1"><dgm:scene3d><a:camera prst="orthographicFront"/>'
            '<a:lightRig rig="threePt" dir="t"/></dgm:scene3d><dgm:sp3d/><dgm:txPr/><dgm:style><a:lnRef idx="2"/><a:fillRef idx="1"/>'
            '<a:effectRef idx="0"/><a:fontRef idx="minor"/></dgm:style></dgm:styleLbl></dgm:styleDef>')
    cs = _x(f'<dgm:colorsDef {ns} uniqueId="urn:microsoft.com/office/officeart/2005/8/colors/accent1_2"><dgm:title val=""/>'
            '<dgm:desc val=""/><dgm:catLst><dgm:cat type="accent1" pri="11200"/></dgm:catLst><dgm:styleLbl name="node1">'
            '<dgm:fillClrLst meth="repeat"><a:schemeClr val="accent1"/></dgm:fillClrLst><dgm:linClrLst meth="repeat">'
            '<a:schemeClr val="lt1"/></dgm:linClrLst><dgm:effectClrLst/><dgm:txLinClrLst/><dgm:txFillClrLst meth="repeat">'
            '<a:schemeClr val="lt1"/></dgm:txFillClrLst><dgm:txEffectClrLst/></dgm:styleLbl></dgm:colorsDef>')
    parts = {f"{prefix}/diagrams/data1.xml": data, f"{prefix}/diagrams/layout1.xml": lay,
             f"{prefix}/diagrams/quickStyle1.xml": qs, f"{prefix}/diagrams/colors1.xml": cs,
             f"{prefix}/diagrams/drawing1.xml": drawing}
    ct = {"data": "application/vnd.openxmlformats-officedocument.drawingml.diagramData+xml",
          "layout": "application/vnd.openxmlformats-officedocument.drawingml.diagramLayout+xml",
          "quickStyle": "application/vnd.openxmlformats-officedocument.drawingml.diagramStyle+xml",
          "colors": "application/vnd.openxmlformats-officedocument.drawingml.diagramColors+xml",
          "drawing": "application/vnd.ms-office.drawingml.diagramDrawing+xml"}
    cts = [(f"{prefix}/diagrams/{k}1.xml", v) for k, v in ct.items()]
    return parts, cts


def _smartart_rels(base="diagrams/"):
    return [("rIdDg1", f"{RT}/diagramData", f"{base}data1.xml"), ("rIdDg2", f"{RT}/diagramLayout", f"{base}layout1.xml"),
            ("rIdDg3", f"{RT}/diagramQuickStyle", f"{base}quickStyle1.xml"), ("rIdDg4", f"{RT}/diagramColors", f"{base}colors1.xml"),
            ("rIdDg5", "http://schemas.microsoft.com/office/2007/relationships/diagramDrawing", f"{base}drawing1.xml")]


def _embedded_xlsx():
    import openpyxl

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["Day", "Heart rate"])
    for d, v in (("Monday", 72), ("Tuesday", 88), ("Wednesday", 79)):
        ws.append([d, v])
    b = io.BytesIO()
    wb.save(b)
    return b.getvalue()


def make_docx(path):
    from docx import Document
    from docx.shared import Inches

    d = Document()
    sec = d.sections[0]
    sec.header.paragraphs[0].text = "Clinical handbook of internal medicine"
    sec.footer.paragraphs[0].text = "FOOTER_PLACEHOLDER"
    d.add_paragraph("TOC_PLACEHOLDER")
    h1 = d.add_heading("Introduction to dosing", level=1)
    d.add_paragraph("Administer oxygen to the patient before the procedure.")
    d.add_paragraph("LINK_PLACEHOLDER")
    c = d.add_paragraph("See the dosing table on page XREF_PLACEHOLDER for details.")
    d.add_comment(c.runs, text="Check the oxygen dose with the senior doctor.", author="Nurse", initials="N")
    d.add_paragraph("FOOTNOTE_PLACEHOLDER")
    d.add_paragraph("TEXTBOX_PLACEHOLDER")
    d.add_picture(io.BytesIO(png_bytes(5)), width=Inches(1.2))
    h2 = d.add_heading("Dosing table", level=1)
    t = d.add_table(rows=3, cols=3)
    t.style = "Table Grid"
    t.cell(0, 0).text = "Drug"
    t.cell(0, 1).text = "Adult dose"
    t.cell(0, 2).text = "Route"
    t.cell(1, 0).text = "Amoxicillin"
    t.cell(1, 1).text = "500 mg every 8 hours"
    t.cell(1, 2).text = "Oral"
    m = t.cell(2, 0).merge(t.cell(2, 2))
    m.text = "Adjust the dose in renal impairment."
    d.add_paragraph("CHART_PLACEHOLDER")
    d.add_paragraph("SMARTART_PLACEHOLDER")
    d.add_paragraph("SHAPE_PLACEHOLDER")
    d.save(path)
    _ = (h1, h2)

    def r(t, rpr=""):
        sp = ' xml:space="preserve"' if t != t.strip() else ""
        return f"<w:r>{rpr}<w:t{sp}>{t}</w:t></w:r>"

    def fld(instr, result, rpr=""):
        return (f'<w:r>{rpr}<w:fldChar w:fldCharType="begin"/></w:r><w:r>{rpr}<w:instrText xml:space="preserve"> {instr} </w:instrText></w:r>'
                f'<w:r>{rpr}<w:fldChar w:fldCharType="separate"/></w:r><w:r>{rpr}<w:t>{result}</w:t></w:r>'
                f'<w:r>{rpr}<w:fldChar w:fldCharType="end"/></w:r>')

    def toc_entry(text, page, bm, style):
        return (f'<w:p><w:pPr><w:pStyle w:val="{style}"/><w:tabs><w:tab w:val="right" w:leader="dot" w:pos="9350"/></w:tabs></w:pPr>'
                f'<w:hyperlink w:anchor="{bm}" w:history="1"><w:r><w:rPr><w:noProof/></w:rPr><w:t>{text}</w:t></w:r>'
                '<w:r><w:rPr><w:noProof/><w:webHidden/></w:rPr><w:tab/></w:r>'
                + fld(f"PAGEREF {bm} \\h", page, "<w:rPr><w:noProof/><w:webHidden/></w:rPr>") + "</w:hyperlink></w:p>")

    toc = (
        '<w:sdt><w:sdtPr><w:id w:val="-1530443718"/><w:docPartObj><w:docPartGallery w:val="Table of Contents"/><w:docPartUnique/>'
        '</w:docPartObj></w:sdtPr><w:sdtContent>'
        '<w:p><w:pPr><w:pStyle w:val="TOCHeading"/></w:pPr>' + r("Table of Contents") + "</w:p>"
        '<w:p><w:pPr><w:pStyle w:val="TOC1"/><w:tabs><w:tab w:val="right" w:leader="dot" w:pos="9350"/></w:tabs></w:pPr>'
        '<w:r><w:fldChar w:fldCharType="begin"/></w:r><w:r><w:instrText xml:space="preserve"> TOC \\o "1-3" \\h \\z \\u </w:instrText></w:r>'
        '<w:r><w:fldChar w:fldCharType="separate"/></w:r>'
        '<w:hyperlink w:anchor="_Toc180000001" w:history="1"><w:r><w:rPr><w:noProof/></w:rPr><w:t>Introduction to dosing</w:t></w:r>'
        '<w:r><w:rPr><w:noProof/><w:webHidden/></w:rPr><w:tab/></w:r>'
        + fld("PAGEREF _Toc180000001 \\h", "1", "<w:rPr><w:noProof/><w:webHidden/></w:rPr>") + "</w:hyperlink></w:p>"
        + toc_entry("Dosing table", "2", "_Toc180000002", "TOC1")
        + '<w:p><w:r><w:fldChar w:fldCharType="end"/></w:r></w:p></w:sdtContent></w:sdt>'
    )
    footer = ('<w:p><w:pPr><w:pStyle w:val="Footer"/><w:jc w:val="center"/></w:pPr>' + r("Page ") + fld("PAGE", "1")
              + r(" of ") + fld("NUMPAGES", "3") + "</w:p>")
    xref = (r("See the dosing table on page ") + fld("PAGEREF _Toc180000002 \\h", "2") + r(" for details."))
    footnote = (r("Amoxicillin is a penicillin antibiotic.")
                + '<w:r><w:rPr><w:rStyle w:val="FootnoteReference"/></w:rPr><w:footnoteReference w:id="1"/></w:r>'
                + r(" It is widely used."))
    vml_tb = ('<w:r><mc:AlternateContent><mc:Choice Requires="wps"><w:drawing>'
              '<wp:anchor distT="45720" distB="45720" distL="114300" distR="114300" simplePos="0" relativeHeight="251659264" behindDoc="0" '
              'locked="0" layoutInCell="1" allowOverlap="1"><wp:simplePos x="0" y="0"/><wp:positionH relativeFrom="column">'
              '<wp:posOffset>3200400</wp:posOffset></wp:positionH><wp:positionV relativeFrom="paragraph"><wp:posOffset>114300</wp:posOffset>'
              '</wp:positionV><wp:extent cx="2360930" cy="1404620"/><wp:effectExtent l="0" t="0" r="22860" b="11430"/><wp:wrapSquare wrapText="bothSides"/>'
              '<wp:docPr id="217" name="Text Box 2"/><wp:cNvGraphicFramePr><a:graphicFrameLocks/></wp:cNvGraphicFramePr>'
              '<a:graphic><a:graphicData uri="http://schemas.microsoft.com/office/word/2010/wordprocessingShape"><wps:wsp>'
              '<wps:cNvSpPr txBox="1"><a:spLocks noChangeArrowheads="1"/></wps:cNvSpPr><wps:spPr bwMode="auto"><a:xfrm>'
              '<a:off x="0" y="0"/><a:ext cx="2360930" cy="1404620"/></a:xfrm><a:prstGeom prst="rect"><a:avLst/></a:prstGeom>'
              '<a:solidFill><a:srgbClr val="FFFFFF"/></a:solidFill><a:ln w="9525"><a:solidFill><a:srgbClr val="000000"/></a:solidFill>'
              '<a:miter lim="800000"/><a:headEnd/><a:tailEnd/></a:ln></wps:spPr><wps:txbx><w:txbxContent>'
              '<w:p><w:r><w:rPr><w:b/></w:rPr><w:t>Warning:</w:t></w:r>' + r(" high dose may cause seizures.") + '</w:p>'
              '<w:p>' + r("Monitor the patient closely.") + '</w:p>'
              '</w:txbxContent></wps:txbx><wps:bodyPr rot="0" vert="horz" wrap="square" lIns="91440" tIns="45720" rIns="91440" bIns="45720" '
              'anchor="t" anchorCtr="0"><a:spAutoFit/></wps:bodyPr></wps:wsp></a:graphicData></a:graphic>'
              '<wp14:sizeRelH relativeFrom="margin"><wp14:pctWidth>40000</wp14:pctWidth></wp14:sizeRelH>'
              '<wp14:sizeRelV relativeFrom="margin"><wp14:pctHeight>20000</wp14:pctHeight></wp14:sizeRelV></wp:anchor></w:drawing>'
              '</mc:Choice><mc:Fallback><w:pict><v:shapetype id="_x0000_t202" coordsize="21600,21600" o:spt="202" path="m,l,21600r21600,l21600,xe">'
              '<v:stroke joinstyle="miter"/><v:path gradientshapeok="t" o:connecttype="rect"/></v:shapetype>'
              '<v:shape id="Text Box 2" o:spid="_x0000_s1026" type="#_x0000_t202" style="position:absolute;margin-left:252pt;'
              'margin-top:9pt;width:185.9pt;height:110.6pt;z-index:251659264;visibility:visible;mso-wrap-style:square" '
              'o:gfxdata=""><v:textbox style="mso-fit-shape-to-text:t"><w:txbxContent>'
              '<w:p><w:r><w:rPr><w:b/></w:rPr><w:t>Warning:</w:t></w:r>' + r(" high dose may cause seizures.") + '</w:p>'
              '<w:p>' + r("Monitor the patient closely.") + '</w:p>'
              '</w:txbxContent></v:textbox><w10:wrap type="square"/></v:shape></w:pict></mc:Fallback></mc:AlternateContent></w:r>')
    textbox = '<w:p>' + r("The box on the right summarises the risk.") + vml_tb + '</w:p>'

    def inline(gid, uri, body, name, cx=5486400, cy=3200400):
        return (f'<w:p><w:r><w:drawing><wp:inline distT="0" distB="0" distL="0" distR="0"><wp:extent cx="{cx}" cy="{cy}"/>'
                f'<wp:effectExtent l="0" t="0" r="0" b="0"/><wp:docPr id="{gid}" name="{name}"/><wp:cNvGraphicFramePr/>'
                f'<a:graphic><a:graphicData uri="{uri}">{body}</a:graphicData></a:graphic></wp:inline></w:drawing></w:r></w:p>')

    chart_p = inline(301, "http://schemas.openxmlformats.org/drawingml/2006/chart", '<c:chart r:id="rIdCh1"/>', "Chart 1")
    smart_p = inline(302, "http://schemas.openxmlformats.org/drawingml/2006/diagram",
                     '<dgm:relIds r:dm="rIdDg1" r:lo="rIdDg2" r:qs="rIdDg3" r:cs="rIdDg4"/>', "Diagram 2", 5486400, 1600200)
    shape_p = ('<w:p><w:r><mc:AlternateContent><mc:Choice Requires="wps"><w:drawing><wp:anchor distT="0" distB="0" distL="114300" distR="114300" '
               'simplePos="0" relativeHeight="251660288" behindDoc="0" locked="0" layoutInCell="1" allowOverlap="1"><wp:simplePos x="0" y="0"/>'
               '<wp:positionH relativeFrom="column"><wp:posOffset>95250</wp:posOffset></wp:positionH><wp:positionV relativeFrom="paragraph">'
               '<wp:posOffset>38100</wp:posOffset></wp:positionV><wp:extent cx="914400" cy="914400"/><wp:effectExtent l="0" t="0" r="19050" b="19050"/>'
               '<wp:wrapNone/><wp:docPr id="303" name="Oval 3"/><wp:cNvGraphicFramePr/><a:graphic>'
               '<a:graphicData uri="http://schemas.microsoft.com/office/word/2010/wordprocessingShape"><wps:wsp><wps:cNvSpPr/><wps:spPr>'
               '<a:xfrm><a:off x="0" y="0"/><a:ext cx="914400" cy="914400"/></a:xfrm><a:prstGeom prst="ellipse"><a:avLst/></a:prstGeom></wps:spPr>'
               '<wps:style><a:lnRef idx="2"><a:schemeClr val="accent1"><a:shade val="15000"/></a:schemeClr></a:lnRef><a:fillRef idx="1">'
               '<a:schemeClr val="accent1"/></a:fillRef><a:effectRef idx="0"><a:schemeClr val="accent1"/></a:effectRef><a:fontRef idx="minor">'
               '<a:schemeClr val="lt1"/></a:fontRef></wps:style><wps:bodyPr rot="0" spcFirstLastPara="0" vertOverflow="overflow" '
               'horzOverflow="overflow" vert="horz" wrap="square" lIns="91440" tIns="45720" rIns="91440" bIns="45720" numCol="1" spcCol="0" '
               'rtlCol="0" fromWordArt="0" anchor="ctr" anchorCtr="0" forceAA="0" compatLnSpc="1"><a:noAutofit/></wps:bodyPr></wps:wsp>'
               '</a:graphicData></a:graphic></wp:anchor></w:drawing></mc:Choice><mc:Fallback><w:pict><v:oval id="Oval 3" o:spid="_x0000_s1027" '
               'style="position:absolute;margin-left:7.5pt;margin-top:3pt;width:1in;height:1in;z-index:251660288;visibility:visible" '
               'fillcolor="#4472c4" strokecolor="#1f3763" strokeweight="1pt"/></w:pict></mc:Fallback></mc:AlternateContent></w:r>'
               + r("Shape caption next to the oval.") + '</w:p>')

    link_p = ('<w:p>' + r("Read the ") + '<w:hyperlink r:id="rIdLk1" w:history="1"><w:r><w:rPr><w:rStyle w:val="Hyperlink"/></w:rPr>'
              '<w:t>national guideline</w:t></w:r></w:hyperlink>' + r(" before prescribing antibiotics.") + '</w:p>')
    reps = {"LINK_PLACEHOLDER": link_p, "TOC_PLACEHOLDER": toc, "TEXTBOX_PLACEHOLDER": textbox, "CHART_PLACEHOLDER": chart_p,
            "SMARTART_PLACEHOLDER": smart_p, "SHAPE_PLACEHOLDER": shape_p}

    def ed_doc(b):
        root = etree.fromstring(b)
        body = root.find(f"{{{W}}}body")
        bm = 0
        for p in list(body):
            txt = "".join(p.itertext())
            if p.tag == f"{{{W}}}p" and txt in reps:
                new = etree.fromstring(f"<w:root {DXMLNS}>{reps[txt]}</w:root>")
                for ch in list(new):
                    p.addprevious(ch)
                body.remove(p)
            elif p.tag == f"{{{W}}}p" and txt == "FOOTNOTE_PLACEHOLDER":
                for rr in p.findall(f"{{{W}}}r"):
                    p.remove(rr)
                for ch in etree.fromstring(f"<w:root {DXMLNS}>{footnote}</w:root>"):
                    p.append(ch)
            elif p.tag == f"{{{W}}}p" and txt.startswith("See the dosing table on page XREF_PLACEHOLDER"):
                # giu commentRangeStart/End + commentReference cua python-docx, thay chu bang chu + truong PAGEREF
                runs = p.findall(f"{{{W}}}r")
                first_text_run = next(rr for rr in runs if rr.find(f"{{{W}}}t") is not None)
                for ch in etree.fromstring(f"<w:root {DXMLNS}>{xref}</w:root>"):
                    first_text_run.addprevious(ch)
                p.remove(first_text_run)
            elif p.tag == f"{{{W}}}p" and txt in ("Introduction to dosing", "Dosing table"):
                bm += 1
                p.insert(1, etree.fromstring(f'<w:bookmarkStart {DXMLNS} w:id="{bm}" w:name="_Toc18000000{bm}"/>'))
                p.append(etree.fromstring(f'<w:bookmarkEnd {DXMLNS} w:id="{bm}"/>'))
        return etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)

    def ed_footer(b):
        root = etree.fromstring(b)
        for p in list(root):
            if "".join(p.itertext()) == "FOOTER_PLACEHOLDER":
                for ch in etree.fromstring(f"<w:root {DXMLNS}>{footer}</w:root>"):
                    p.addprevious(ch)
                root.remove(p)
        return etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)

    with zipfile.ZipFile(path) as z:
        names = z.namelist()
        doc_rels = z.read("word/_rels/document.xml.rels").decode()
    footer_part = next(n for n in names if n.startswith("word/footer") and n.endswith(".xml"))
    footnotes = _x(
        f'<w:footnotes {DXMLNS}><w:footnote w:type="separator" w:id="-1"><w:p><w:pPr><w:spacing w:after="0" w:line="240" w:lineRule="auto"/>'
        '</w:pPr><w:r><w:separator/></w:r></w:p></w:footnote><w:footnote w:type="continuationSeparator" w:id="0"><w:p><w:pPr>'
        '<w:spacing w:after="0" w:line="240" w:lineRule="auto"/></w:pPr><w:r><w:continuationSeparator/></w:r></w:p></w:footnote>'
        '<w:footnote w:id="1"><w:p><w:pPr><w:pStyle w:val="FootnoteText"/></w:pPr><w:r><w:rPr><w:rStyle w:val="FootnoteReference"/></w:rPr>'
        '<w:footnoteRef/></w:r>' + r(" Source: national drug formulary, 2024 edition.") + '</w:p></w:footnote></w:footnotes>')
    parts, cts = _smartart_parts("word", ["Assess airway", "Give oxygen", "Monitor vital signs"])
    parts["word/charts/chart1.xml"] = chart_space_xml("Heart rate trend", "Day", "Beats per minute", "Sheet1!$A$2:$A$4",
                                                      "Sheet1!$B$2:$B$4", "Sheet1!$B$1", "Heart rate",
                                                      ["Monday", "Tuesday", "Wednesday"], [72, 88, 79], ext_rid="rId1")
    parts["word/charts/_rels/chart1.xml.rels"] = _x(
        f'<Relationships xmlns="{PKG_RT}"><Relationship Id="rId1" Type="{RT}/package" '
        'Target="../embeddings/Microsoft_Excel_Worksheet.xlsx"/></Relationships>')
    parts["word/embeddings/Microsoft_Excel_Worksheet.xlsx"] = _embedded_xlsx()
    parts["word/footnotes.xml"] = footnotes
    cts += [("word/charts/chart1.xml", "application/vnd.openxmlformats-officedocument.drawingml.chart+xml"),
            ("word/footnotes.xml", "application/vnd.openxmlformats-officedocument.wordprocessingml.footnotes+xml")]
    rels = _smartart_rels() + [("rIdCh1", f"{RT}/chart", "charts/chart1.xml"), ("rIdFn1", f"{RT}/footnotes", "footnotes.xml")]
    rels_ext = '<Relationship Id="rIdLk1" Type="' + RT + '/hyperlink" Target="https://www.who.int/" TargetMode="External"/>'
    assert "footnotes" not in doc_rels
    _zpatch(path, add=parts, edit={
        "word/document.xml": ed_doc, footer_part: ed_footer,
        "word/_rels/document.xml.rels": lambda b: _add_rels(b, rels).replace(b"</Relationships>", rels_ext.encode() + b"</Relationships>"),
        "[Content_Types].xml": lambda b: _add_ct(b, cts, [("xlsx", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")]),
    })


# ============================================================================ PPTX
def make_pptx(path):
    from pptx import Presentation
    from pptx.chart.data import CategoryChartData
    from pptx.enum.chart import XL_CHART_TYPE
    from pptx.util import Inches, Pt

    prs = Presentation()
    s1 = prs.slides.add_slide(prs.slide_layouts[1])
    s1.shapes.title.text = "Management of sepsis"
    body = s1.placeholders[1].text_frame
    body.text = "Give antibiotics within one hour."
    p = body.add_paragraph()
    p.text = "Measure lactate and take blood cultures."
    p.level = 1
    tb = s1.shapes.add_textbox(Inches(6), Inches(5.5), Inches(3.5), Inches(1))
    tb.text_frame.text = "Source: international guideline"
    tb.text_frame.paragraphs[0].runs[0].font.size = Pt(12)
    s1.notes_slide.notes_text_frame.text = "Speaker note: emphasise early treatment."
    # khung chu co NGAT DONG (a:br, Shift+Enter) + truong so trang chieu (a:fld slidenum) nhu PowerPoint ghi
    tb2 = s1.shapes.add_textbox(Inches(0.5), Inches(5.5), Inches(5), Inches(1))
    p2 = tb2.text_frame.paragraphs[0]._p
    A_ = "http://schemas.openxmlformats.org/drawingml/2006/main"
    for ch in list(p2):
        p2.remove(ch)
    frag = etree.fromstring(
        f'<a:p xmlns:a="{A_}"><a:r><a:rPr lang="en-US" sz="1400" b="1"/><a:t>Key point:</a:t></a:r>'
        '<a:r><a:rPr lang="en-US" sz="1400"/><a:t xml:space="preserve"> start fluids early</a:t></a:r>'
        '<a:br><a:rPr lang="en-US" sz="1400"/></a:br><a:r><a:rPr lang="en-US" sz="1400"/><a:t>and reassess every hour</a:t></a:r>'
        '<a:r><a:rPr lang="en-US" sz="1400"/><a:t xml:space="preserve"> (slide </a:t></a:r>'
        '<a:fld id="{B6F15528-21DE-4FAA-801E-634DDDAF4B2B}" type="slidenum"><a:rPr lang="en-US" sz="1400"/><a:t>1</a:t></a:fld>'
        '<a:r><a:rPr lang="en-US" sz="1400"/><a:t>)</a:t></a:r><a:endParaRPr lang="en-US" sz="1400"/></a:p>')
    for ch in list(frag):
        p2.append(ch)

    s2 = prs.slides.add_slide(prs.slide_layouts[5])
    s2.shapes.title.text = "Antibiotic doses"
    rows, cols = 3, 3
    tbl = s2.shapes.add_table(rows, cols, Inches(0.5), Inches(1.5), Inches(9), Inches(1.5)).table
    for ci, h in enumerate(["Drug", "Dose", "Interval"]):
        tbl.cell(0, ci).text = h
    for ci, v in enumerate(["Ceftriaxone", "2 g", "Every 24 hours"]):
        tbl.cell(1, ci).text = v
    tbl.cell(2, 0).merge(tbl.cell(2, 2))
    tbl.cell(2, 0).text = "Adjust the dose in renal failure."
    cd = CategoryChartData()
    cd.categories = ["Week 1", "Week 2", "Week 3"]
    cd.add_series("Survival rate", (0.61, 0.72, 0.8))
    gf = s2.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, Inches(0.5), Inches(3.3), Inches(6), Inches(3.5), cd)
    ch = gf.chart
    ch.has_title = True
    ch.chart_title.text_frame.text = "Survival by week"
    ch.category_axis.has_title = True
    ch.category_axis.axis_title.text_frame.text = "Week of treatment"
    ch.value_axis.has_title = True
    ch.value_axis.axis_title.text_frame.text = "Survival rate"
    pic = s2.shapes.add_picture(io.BytesIO(png_bytes(7)), Inches(7), Inches(4), Inches(2), Inches(1.4))
    _ = pic
    s2.notes_slide.notes_text_frame.text = "Speaker note: doses are for adults."
    prs.save(path)

    with zipfile.ZipFile(path) as z:
        names = z.namelist()
    slide1 = "ppt/slides/slide1.xml"
    assert slide1 in names
    P = "http://schemas.openxmlformats.org/presentationml/2006/main"
    authors = _x(f'<p:cmAuthorLst xmlns:p="{P}"><p:cmAuthor id="1" name="Reviewer" initials="RV" lastIdx="2" clrIdx="0"/></p:cmAuthorLst>')
    comment = _x(f'<p:cmLst xmlns:p="{P}"><p:cm authorId="1" dt="2026-11-20T10:00:00.000" idx="1"><p:pos x="10" y="10"/>'
                 '<p:text>Please add the dose for children.</p:text></p:cm>'
                 '<p:cm authorId="1" dt="2026-11-20T10:05:00.000" idx="2"><p:pos x="400" y="200"/>'
                 '<p:text>Check the lactate threshold.</p:text></p:cm></p:cmLst>')
    _zpatch(path, add={"ppt/commentAuthors.xml": authors, "ppt/comments/comment1.xml": comment}, edit={
        "ppt/slides/_rels/slide1.xml.rels": lambda b: _add_rels(b, [("rIdCm1", f"{RT}/comments", "../comments/comment1.xml")]),
        "ppt/_rels/presentation.xml.rels": lambda b: _add_rels(b, [("rIdCa1", f"{RT}/commentAuthors", "commentAuthors.xml")]),
        "[Content_Types].xml": lambda b: _add_ct(b, [
            ("ppt/commentAuthors.xml", "application/vnd.openxmlformats-officedocument.presentationml.commentAuthors+xml"),
            ("ppt/comments/comment1.xml", "application/vnd.openxmlformats-officedocument.presentationml.comments+xml")]),
    })


def make_all(folder):
    os.makedirs(folder, exist_ok=True)
    out = {}
    for ext, fn in ((".xlsx", make_xlsx), (".docx", make_docx), (".pptx", make_pptx)):
        p = os.path.join(folder, "real" + ext)
        fn(p)
        out[ext] = p
    return out


if __name__ == "__main__":
    print(make_all(sys.argv[1] if len(sys.argv) > 1 else "."))
