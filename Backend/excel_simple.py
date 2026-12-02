"""Escribe un archivo .xlsx sencillo (encabezado en negrita, filtros y columnas anchas).

No necesita librerías externas: un .xlsx es un .zip con archivos XML.
"""
import zipfile
from xml.sax.saxutils import escape


def _columna(indice):
    letras = ''
    indice += 1
    while indice:
        indice, resto = divmod(indice - 1, 26)
        letras = chr(65 + resto) + letras
    return letras


def _celda(ref, valor, estilo):
    if valor is None or valor == '':
        return f'<c r="{ref}" s="{estilo}"/>'
    if isinstance(valor, (int, float)) and not isinstance(valor, bool):
        return f'<c r="{ref}" s="{estilo}"><v>{valor}</v></c>'
    texto = escape(str(valor))
    return f'<c r="{ref}" s="{estilo}" t="inlineStr"><is><t xml:space="preserve">{texto}</t></is></c>'


def _hoja(encabezados, filas):
    anchos = [len(str(e)) for e in encabezados]
    for fila in filas:
        for i, valor in enumerate(fila):
            anchos[i] = max(anchos[i], len(str(valor)) if valor is not None else 0)
    cols = ''.join(f'<col min="{i + 1}" max="{i + 1}" width="{min(max(a + 3, 10), 60)}" customWidth="1"/>'
                   for i, a in enumerate(anchos))
    xml_filas = []
    for r, fila in enumerate([encabezados] + list(filas), start=1):
        estilo = 1 if r == 1 else 0
        celdas = ''.join(_celda(f'{_columna(c)}{r}', v, estilo) for c, v in enumerate(fila))
        xml_filas.append(f'<row r="{r}">{celdas}</row>')
    ultima = f'{_columna(len(encabezados) - 1)}{len(filas) + 1}'
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        '<sheetViews><sheetView workbookViewId="0"><pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/>'
        '</sheetView></sheetViews>'
        f'<cols>{cols}</cols><sheetData>{"".join(xml_filas)}</sheetData>'
        f'<autoFilter ref="A1:{ultima}"/></worksheet>'
    )


def escribir_xlsx(ruta, hojas):
    """hojas: lista de (nombre, encabezados, filas)."""
    estilos = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        '<fonts count="2"><font><sz val="11"/><name val="Calibri"/></font>'
        '<font><b/><sz val="11"/><color rgb="FFFFFFFF"/><name val="Calibri"/></font></fonts>'
        '<fills count="3"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill>'
        '<fill><patternFill patternType="solid"><fgColor rgb="FF2F4156"/><bgColor indexed="64"/></patternFill></fill></fills>'
        '<borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders>'
        '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'
        '<cellXfs count="2"><xf numFmtId="49" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1"/>'
        '<xf numFmtId="49" fontId="1" fillId="2" borderId="0" xfId="0" applyFont="1" applyFill="1" applyNumberFormat="1"/></cellXfs>'
        '<cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles>'
        '</styleSheet>'
    )
    libro_hojas = ''.join(f'<sheet name="{escape(n)}" sheetId="{i}" r:id="rId{i}"/>'
                          for i, (n, _, _) in enumerate(hojas, start=1))
    relaciones = ''.join(
        f'<Relationship Id="rId{i}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" '
        f'Target="worksheets/sheet{i}.xml"/>' for i in range(1, len(hojas) + 1))
    relaciones += (f'<Relationship Id="rId{len(hojas) + 1}" '
                   'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>')
    tipos_hojas = ''.join(
        f'<Override PartName="/xl/worksheets/sheet{i}.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
        for i in range(1, len(hojas) + 1))
    with zipfile.ZipFile(ruta, 'w', zipfile.ZIP_DEFLATED) as z:
        z.writestr('[Content_Types].xml',
                   '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                   '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                   '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                   '<Default Extension="xml" ContentType="application/xml"/>'
                   '<Override PartName="/xl/workbook.xml" '
                   'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
                   '<Override PartName="/xl/styles.xml" '
                   'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>'
                   f'{tipos_hojas}</Types>')
        z.writestr('_rels/.rels',
                   '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                   '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   '<Relationship Id="rId1" '
                   'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" '
                   'Target="xl/workbook.xml"/></Relationships>')
        z.writestr('xl/workbook.xml',
                   '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                   '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
                   'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
                   f'<sheets>{libro_hojas}</sheets></workbook>')
        z.writestr('xl/_rels/workbook.xml.rels',
                   '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                   f'<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">{relaciones}'
                   '</Relationships>')
        z.writestr('xl/styles.xml', estilos)
        for i, (_, encabezados, filas) in enumerate(hojas, start=1):
            z.writestr(f'xl/worksheets/sheet{i}.xml', _hoja(encabezados, filas))


def xlsx_bytes(hojas):
    """Igual que escribir_xlsx, pero devuelve el archivo en memoria (para descargarlo desde la API)."""
    from io import BytesIO
    memoria = BytesIO()
    escribir_xlsx(memoria, hojas)
    return memoria.getvalue()


def respuesta_xlsx(nombre_archivo, hojas):
    """Respuesta Flask que descarga el libro de Excel con el nombre indicado."""
    from flask import Response
    tipo = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
    return Response(xlsx_bytes(hojas), mimetype=tipo,
                    headers={'Content-Disposition': f'attachment; filename="{nombre_archivo}"'})
