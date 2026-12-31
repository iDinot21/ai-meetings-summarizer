"""
Convertidor de Markdown a diferentes formatos de documento.
Soporta: Word (.docx), PDF, TXT
"""

import re
import logging
import tempfile
import os
from typing import Optional, Dict, Any, Tuple
from datetime import datetime
from io import BytesIO

logger = logging.getLogger(__name__)


# ═══════════════════════════════════════════════════════════════════════════════
# CONFIGURACIÓN DE ESTILOS WORD (.docx)
# ═══════════════════════════════════════════════════════════════════════════════
# Modifica estas variables para ajustar el formato del documento Word

# --- FUENTES ---
WORD_FONT_FAMILY = "Calibri"              # Fuente principal del documento
WORD_FONT_FAMILY_CODE = "Consolas"        # Fuente para código

# --- TAMAÑOS DE FUENTE (en puntos) ---
WORD_FONT_SIZE_TITLE = 24                 # Título principal (H1)
WORD_FONT_SIZE_H1 = 18                    # Encabezado nivel 1
WORD_FONT_SIZE_H2 = 14                    # Encabezado nivel 2
WORD_FONT_SIZE_H3 = 12                    # Encabezado nivel 3
WORD_FONT_SIZE_BODY = 11                  # Texto normal
WORD_FONT_SIZE_METADATA = 10              # Metadata (fecha, autor)
WORD_FONT_SIZE_FOOTER = 8                 # Pie de página
WORD_FONT_SIZE_CODE = 9                   # Código

# --- COLORES (RGB) ---
WORD_COLOR_TITLE = (26, 54, 93)           # Color del título (#1a365d)
WORD_COLOR_HEADING = (44, 82, 130)        # Color de encabezados (#2c5282)
WORD_COLOR_BODY = (51, 51, 51)            # Color de texto normal (#333333)
WORD_COLOR_METADATA = (100, 100, 100)     # Color de metadata
WORD_COLOR_FOOTER = (150, 150, 150)       # Color del pie de página
WORD_COLOR_LINK = (49, 130, 206)          # Color de enlaces (#3182ce)
WORD_COLOR_QUOTE = (80, 80, 80)           # Color de citas

# --- MÁRGENES Y ESPACIADO ---
WORD_QUOTE_INDENT = 0.5                   # Indentación de citas (pulgadas)
WORD_LINE_SPACING = 1.15                  # Espaciado entre líneas

# --- ALINEACIÓN ---
# Opciones: 'LEFT', 'CENTER', 'RIGHT', 'JUSTIFY'
WORD_ALIGN_TITLE = 'CENTER'               # Alineación del título
WORD_ALIGN_METADATA = 'CENTER'            # Alineación de metadata
WORD_ALIGN_BODY = 'JUSTIFY'               # Alineación del cuerpo
WORD_ALIGN_FOOTER = 'CENTER'              # Alineación del pie


# ═══════════════════════════════════════════════════════════════════════════════
# CONFIGURACIÓN DE ESTILOS PDF
# ═══════════════════════════════════════════════════════════════════════════════

# --- FUENTES PDF ---
PDF_FONT_FAMILY = "Helvetica" # Usar fuentes estándar para evitar problemas
PDF_FONT_FAMILY_CODE = "Courier"

# --- TAMAÑOS PDF (en pt) ---
PDF_FONT_SIZE_TITLE = 24
PDF_FONT_SIZE_H2 = 18
PDF_FONT_SIZE_H3 = 14
PDF_FONT_SIZE_BODY = 10
PDF_FONT_SIZE_METADATA = 10
PDF_FONT_SIZE_CODE = 9

# --- COLORES PDF (hexadecimal) ---
PDF_COLOR_TITLE = "#1a365d"
PDF_COLOR_H2 = "#2c5282"
PDF_COLOR_H3 = "#2b6cb0"
PDF_COLOR_BODY = "#333333"
PDF_COLOR_METADATA = "#718096"
PDF_COLOR_ACCENT = "#3182ce"

# --- MÁRGENES PDF ---
PDF_PAGE_MARGIN = "2cm"
PDF_LINE_HEIGHT = 1.5


# ═══════════════════════════════════════════════════════════════════════════════
# DEPENDENCIAS OPCIONALES
# ═══════════════════════════════════════════════════════════════════════════════

try:
    from docx import Document
    from docx.shared import Inches, Pt, RGBColor
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.enum.style import WD_STYLE_TYPE
    DOCX_AVAILABLE = True
except ImportError:
    DOCX_AVAILABLE = False
    logger.warning("python-docx no instalado. Instalar con: pip install python-docx")

try:
    import markdown
    MARKDOWN_AVAILABLE = True
except ImportError:
    MARKDOWN_AVAILABLE = False
    logger.warning("markdown no instalado. Instalar con: pip install markdown")

try:
    from xhtml2pdf import pisa
    XHTML2PDF_AVAILABLE = True
except ImportError:
    XHTML2PDF_AVAILABLE = False
    pisa = None
    logger.warning("xhtml2pdf no instalado. PDF no disponible. Instalar con: pip install xhtml2pdf")


# ═══════════════════════════════════════════════════════════════════════════════
# FUNCIONES AUXILIARES
# ═══════════════════════════════════════════════════════════════════════════════

def _get_alignment(align_str: str):
    """Convierte string de alineación a constante de python-docx."""
    if not DOCX_AVAILABLE:
        return None
    alignments = {
        'LEFT': WD_ALIGN_PARAGRAPH.LEFT,
        'CENTER': WD_ALIGN_PARAGRAPH.CENTER,
        'RIGHT': WD_ALIGN_PARAGRAPH.RIGHT,
        'JUSTIFY': WD_ALIGN_PARAGRAPH.JUSTIFY
    }
    return alignments.get(align_str.upper(), WD_ALIGN_PARAGRAPH.LEFT)


class MarkdownConverter:
    """
    Convierte texto Markdown a diferentes formatos de documento.
    """
    
    SUPPORTED_FORMATS = {
        'docx': {
            'name': 'Microsoft Word',
            'extension': '.docx',
            'mime_type': 'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
            'available': DOCX_AVAILABLE
        },
        'pdf': {
            'name': 'PDF',
            'extension': '.pdf',
            'mime_type': 'application/pdf',
            'available': XHTML2PDF_AVAILABLE and MARKDOWN_AVAILABLE
        },
        'txt': {
            'name': 'Texto Plano',
            'extension': '.txt',
            'mime_type': 'text/plain',
            'available': True
        }
    }
    
    def __init__(self):
        self.markdown_parser = None
        if MARKDOWN_AVAILABLE:
            self.markdown_parser = markdown.Markdown(
                extensions=['tables', 'fenced_code', 'sane_lists']
            )
    
    def get_available_formats(self) -> Dict[str, Dict[str, Any]]:
        """Retorna los formatos disponibles según las dependencias instaladas."""
        return {
            fmt: info for fmt, info in self.SUPPORTED_FORMATS.items()
            if info['available']
        }
    
    def convert(
        self,
        markdown_text: str,
        output_format: str,
        title: Optional[str] = None,
        metadata: Optional[Dict[str, Any]] = None
    ) -> Tuple[bytes, str, str]:
        """
        Convierte Markdown al formato especificado.
        
        Args:
            markdown_text: Texto en formato Markdown
            output_format: Formato de salida ('docx', 'pdf', 'txt')
            title: Título del documento
            metadata: Metadata adicional (fecha, autor, etc.)
            
        Returns:
            Tuple: (contenido_bytes, nombre_archivo, mime_type)
        """
        if output_format not in self.SUPPORTED_FORMATS:
            raise ValueError(f"Formato no soportado: {output_format}. Formatos disponibles: docx, pdf, txt")
        
        format_info = self.SUPPORTED_FORMATS[output_format]
        if not format_info['available']:
            raise ValueError(f"Formato {output_format} no disponible. Instalar dependencias.")
        
        title = title or "Documento"
        metadata = metadata or {}
        
        # Generar nombre de archivo
        safe_title = re.sub(r'[^\w\s-]', '', title)[:50].strip()
        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        filename = f"{safe_title}_{timestamp}{format_info['extension']}"
        
        # Convertir según formato
        try:
            if output_format == 'docx':
                content = self._to_docx(markdown_text, title, metadata)
            elif output_format == 'pdf':
                content = self._to_pdf(markdown_text, title, metadata)
            elif output_format == 'txt':
                content = self._to_txt(markdown_text, title, metadata)
            else:
                raise ValueError(f"Formato no implementado: {output_format}")
            
            return content, filename, format_info['mime_type']
            
        except Exception as e:
            logger.error(f"Error convirtiendo documento a {output_format}: {str(e)}", exc_info=True)
            raise RuntimeError(f"Error generando documento: {str(e)}")
    
    def _md_to_html(self, markdown_text: str) -> str:
        """Convierte Markdown a HTML."""
        if not self.markdown_parser:
            # Fallback básico sin librería
            html = markdown_text.replace('\n\n', '</p><p>')
            html = f"<p>{html}</p>"
            return html
        
        self.markdown_parser.reset()
        html = self.markdown_parser.convert(markdown_text)
        
        # Post-procesar para agregar estilos inline a las tablas
        # xhtml2pdf respeta mejor los estilos inline que CSS externo
        table_style = 'style="width:100%; border-collapse:collapse; border-spacing:0; border:1px solid #666; margin:10px 0; font-size:9pt;"'
        th_style = 'style="border:1px solid #666; padding:4px 6px; background-color:#1a365d; color:white; font-weight:bold; text-align:center; vertical-align:middle;"'
        td_style = 'style="border:1px solid #666; padding:4px 6px; text-align:center; vertical-align:middle;"'
        
        html = re.sub(r'<table>', f'<table {table_style} cellspacing="0" cellpadding="0">', html)
        html = re.sub(r'<th>', f'<th {th_style}>', html)
        html = re.sub(r'<td>', f'<td {td_style}>', html)
        
        return html
    
    def _to_docx(
        self,
        markdown_text: str,
        title: str,
        metadata: Dict[str, Any]
    ) -> bytes:
        """Convierte Markdown a documento Word."""
        if not DOCX_AVAILABLE:
            raise ImportError("python-docx no está instalado")
        
        doc = Document()
        
        # Título principal
        title_para = doc.add_heading(title, 0)
        title_para.alignment = _get_alignment(WORD_ALIGN_TITLE)
        for run in title_para.runs:
            run.font.name = WORD_FONT_FAMILY
            run.font.size = Pt(WORD_FONT_SIZE_TITLE)
            run.font.color.rgb = RGBColor(*WORD_COLOR_TITLE)
        
        # Metadata
        if metadata:
            meta_para = doc.add_paragraph()
            meta_para.alignment = _get_alignment(WORD_ALIGN_METADATA)
            if metadata.get('date'):
                meta_run = meta_para.add_run(f"Fecha: {metadata['date']}")
                meta_run.font.name = WORD_FONT_FAMILY
                meta_run.font.size = Pt(WORD_FONT_SIZE_METADATA)
                meta_run.font.color.rgb = RGBColor(*WORD_COLOR_METADATA)
            if metadata.get('recording_name'):
                meta_para.add_run('\n')
                rec_run = meta_para.add_run(f"Grabación: {metadata['recording_name']}")
                rec_run.font.name = WORD_FONT_FAMILY
                rec_run.font.size = Pt(WORD_FONT_SIZE_METADATA)
                rec_run.font.color.rgb = RGBColor(*WORD_COLOR_METADATA)
        
        doc.add_paragraph()  # Espacio
        
        # Procesar contenido Markdown
        self._parse_markdown_to_docx(doc, markdown_text)
        
        # Pie de página
        doc.add_paragraph()
        footer = doc.add_paragraph()
        footer.alignment = _get_alignment(WORD_ALIGN_FOOTER)
        footer_run = footer.add_run(f"Generado por MeetingsSummarizer - {datetime.now().strftime('%Y-%m-%d %H:%M')}")
        footer_run.font.name = WORD_FONT_FAMILY
        footer_run.font.size = Pt(WORD_FONT_SIZE_FOOTER)
        footer_run.font.color.rgb = RGBColor(*WORD_COLOR_FOOTER)
        
        # Guardar a bytes
        buffer = BytesIO()
        doc.save(buffer)
        buffer.seek(0)
        return buffer.getvalue()
    
    def _parse_markdown_to_docx(self, doc: Document, markdown_text: str):
        """Parsea Markdown y lo agrega al documento Word."""
        lines = markdown_text.split('\n')
        in_code_block = False
        code_content = []
        in_list = False
        in_table = False
        table_rows = []
        
        for line in lines:
            # Bloques de código
            if line.strip().startswith('```'):
                if in_code_block:
                    # Fin del bloque de código
                    code_para = doc.add_paragraph()
                    code_run = code_para.add_run('\n'.join(code_content))
                    code_run.font.name = WORD_FONT_FAMILY_CODE
                    code_run.font.size = Pt(WORD_FONT_SIZE_CODE)
                    code_content = []
                in_code_block = not in_code_block
                continue
            
            if in_code_block:
                code_content.append(line)
                continue
            
            # Detectar tablas Markdown
            stripped_line = line.strip()
            # Una línea de tabla debe tener al menos una tubería, pero cuidado con texto normal
            # Verificación simple: comienza o termina con | o tiene multiples |
            is_table_line = '|' in stripped_line and (stripped_line.startswith('|') or stripped_line.count('|') >= 2)
            # Detectar línea separadora |---|
            is_separator_line = bool(re.match(r'^[\|\s\-:]+$', stripped_line)) and '|' in stripped_line and '-' in stripped_line
            
            if is_table_line:
                if not in_table:
                    in_table = True
                    table_rows = []
                
                # Ignorar líneas separadoras
                if not is_separator_line:
                    # Parsear celdas
                    if stripped_line.startswith('|') and stripped_line.endswith('|'):
                        cells = [cell.strip() for cell in stripped_line.split('|')[1:-1]]
                    elif stripped_line.startswith('|'):
                        cells = [cell.strip() for cell in stripped_line.split('|')[1:]]
                    elif stripped_line.endswith('|'):
                        cells = [cell.strip() for cell in stripped_line.split('|')[:-1]]
                    else:
                        cells = [cell.strip() for cell in stripped_line.split('|')]
                    
                    if cells and any(c for c in cells):
                        table_rows.append(cells)
                continue
            elif in_table:
                # Fin de la tabla
                if table_rows:
                    self._add_table_to_docx(doc, table_rows)
                in_table = False
                table_rows = []
            
            # Líneas vacías
            if not line.strip():
                if not in_list:
                    doc.add_paragraph()
                in_list = False
                continue
            
            # Encabezados
            if line.startswith('# '):
                heading = doc.add_heading(line[2:].strip(), 1)
                self._apply_heading_style(heading, 1)
            elif line.startswith('## '):
                heading = doc.add_heading(line[3:].strip(), 2)
                self._apply_heading_style(heading, 2)
            elif line.startswith('### '):
                heading = doc.add_heading(line[4:].strip(), 3)
                self._apply_heading_style(heading, 3)
            elif line.startswith('#### '):
                heading = doc.add_heading(line[5:].strip(), 4)
                self._apply_heading_style(heading, 4)
            
            # Listas
            elif line.strip().startswith('- ') or line.strip().startswith('* '):
                text = line.strip()[2:]
                para = doc.add_paragraph(style='List Bullet')
                self._add_formatted_text(para, text)
                in_list = True
            
            elif re.match(r'^\d+\.\s', line.strip()):
                text = re.sub(r'^\d+\.\s', '', line.strip())
                para = doc.add_paragraph(style='List Number')
                self._add_formatted_text(para, text)
                in_list = True
            
            # Citas
            elif line.strip().startswith('>'):
                text = line.strip()[1:].strip()
                para = doc.add_paragraph()
                para.paragraph_format.left_indent = Inches(WORD_QUOTE_INDENT)
                run = para.add_run(text)
                run.font.name = WORD_FONT_FAMILY
                run.font.size = Pt(WORD_FONT_SIZE_BODY)
                run.font.italic = True
                run.font.color.rgb = RGBColor(*WORD_COLOR_QUOTE)
            
            # Línea horizontal
            elif line.strip() in ['---', '***', '___']:
                doc.add_paragraph('─' * 50)
            
            # Párrafo normal
            else:
                para = doc.add_paragraph()
                para.alignment = _get_alignment(WORD_ALIGN_BODY)
                self._add_formatted_text(para, line)
                in_list = False
        
        # Procesar tabla si quedó pendiente
        if in_table and table_rows:
            self._add_table_to_docx(doc, table_rows)

    def _apply_heading_style(self, heading, level):
        """Aplica estilos a los encabezados de Word."""
        size = {1: WORD_FONT_SIZE_H1, 2: WORD_FONT_SIZE_H2, 3: WORD_FONT_SIZE_H3, 4: WORD_FONT_SIZE_BODY}.get(level, WORD_FONT_SIZE_BODY)
        for run in heading.runs:
            run.font.name = WORD_FONT_FAMILY
            run.font.size = Pt(size)
            run.font.color.rgb = RGBColor(*WORD_COLOR_HEADING)
    
    def _add_formatted_text(self, paragraph, text: str):
        """Agrega texto con formato (negrita, cursiva, código) al párrafo."""
        pattern = r'(\*\*[^*]+\*\*|\*[^*]+\*|`[^`]+`|\[[^\]]+\]\([^)]+\))'
        parts = re.split(pattern, text)
        
        for part in parts:
            if not part:
                continue
            
            # Negrita
            if part.startswith('**') and part.endswith('**'):
                run = paragraph.add_run(part[2:-2])
                run.font.name = WORD_FONT_FAMILY
                run.font.size = Pt(WORD_FONT_SIZE_BODY)
                run.bold = True
            # Cursiva
            elif part.startswith('*') and part.endswith('*'):
                run = paragraph.add_run(part[1:-1])
                run.font.name = WORD_FONT_FAMILY
                run.font.size = Pt(WORD_FONT_SIZE_BODY)
                run.italic = True
            # Código inline
            elif part.startswith('`') and part.endswith('`'):
                run = paragraph.add_run(part[1:-1])
                run.font.name = WORD_FONT_FAMILY_CODE
                run.font.size = Pt(WORD_FONT_SIZE_CODE)
            # Links
            elif part.startswith('[') and ')' in part:
                match = re.match(r'\[([^\]]+)\]\(([^)]+)\)', part)
                if match:
                    run = paragraph.add_run(match.group(1))
                    run.font.name = WORD_FONT_FAMILY
                    run.font.size = Pt(WORD_FONT_SIZE_BODY)
                    run.font.color.rgb = RGBColor(*WORD_COLOR_LINK)
                    run.underline = True
                else:
                    run = paragraph.add_run(part)
                    run.font.name = WORD_FONT_FAMILY
                    run.font.size = Pt(WORD_FONT_SIZE_BODY)
            else:
                run = paragraph.add_run(part)
                run.font.name = WORD_FONT_FAMILY
                run.font.size = Pt(WORD_FONT_SIZE_BODY)
                run.font.color.rgb = RGBColor(*WORD_COLOR_BODY)
    
    def _add_table_to_docx(self, doc: Document, table_rows: list):
        """Agrega una tabla al documento Word."""
        if not table_rows:
            return
        
        table_rows = [row for row in table_rows if row and any(cell.strip() for cell in row)]
        if not table_rows:
            return
        
        num_cols = max(len(row) for row in table_rows)
        num_rows = len(table_rows)
        if num_cols == 0 or num_rows == 0:
            return
        
        table = doc.add_table(rows=num_rows, cols=num_cols)
        table.style = 'Table Grid'
        table.autofit = True
        
        for row_idx, row_data in enumerate(table_rows):
            row = table.rows[row_idx]
            for col_idx in range(num_cols):
                cell = row.cells[col_idx]
                cell_text = row_data[col_idx].strip() if col_idx < len(row_data) else ""
                cell.text = ""
                paragraph = cell.paragraphs[0]
                self._add_formatted_text_to_cell(paragraph, cell_text, is_header=(row_idx == 0))
        
        # Aplicar estilo de encabezado
        if len(table.rows) > 0:
            try:
                from docx.oxml.ns import nsdecls
                from docx.oxml import parse_xml
                header_row = table.rows[0]
                for cell in header_row.cells:
                    shading = parse_xml(f'<w:shd {nsdecls("w")} w:fill="1A365D"/>')
                    cell._tc.get_or_add_tcPr().append(shading)
                    for paragraph in cell.paragraphs:
                        for run in paragraph.runs:
                            run.font.color.rgb = RGBColor(255, 255, 255)
            except Exception:
                pass
        
        doc.add_paragraph()
    
    def _add_formatted_text_to_cell(self, paragraph, text: str, is_header: bool = False):
        """Agrega texto con formato a una celda de tabla."""
        pattern = r'(\*\*[^*]+\*\*|\*[^*]+\*)'
        parts = re.split(pattern, text)
        
        for part in parts:
            if not part:
                continue
            if part.startswith('**') and part.endswith('**'):
                run = paragraph.add_run(part[2:-2])
                run.bold = True
            elif part.startswith('*') and part.endswith('*'):
                run = paragraph.add_run(part[1:-1])
                run.italic = True
            else:
                run = paragraph.add_run(part)
            
            run.font.name = WORD_FONT_FAMILY
            run.font.size = Pt(WORD_FONT_SIZE_BODY)
            
            if is_header:
                run.bold = True
                run.font.color.rgb = RGBColor(255, 255, 255)
            else:
                run.font.color.rgb = RGBColor(*WORD_COLOR_BODY)
    
    def _to_pdf(
        self,
        markdown_text: str,
        title: str,
        metadata: Dict[str, Any]
    ) -> bytes:
        """Convierte Markdown a PDF usando xhtml2pdf."""
        if not XHTML2PDF_AVAILABLE:
            raise ImportError("xhtml2pdf no está instalado. Instalar con: pip install xhtml2pdf")
        
        # Convertir MD a HTML
        html_content = self._md_to_html(markdown_text)
        
        date_str = metadata.get('date', datetime.now().strftime('%Y-%m-%d'))
        recording_name = metadata.get('recording_name', '')
        
        # Función interna para generar PDF con opciones de orientación
        def generate_pdf_bytes(orientation='portrait'):
            # Ajustar tamaño de página según orientación
            page_size = "letter landscape" if orientation == 'landscape' else "letter"
            # Márgenes
            margin = "1cm" if orientation == 'portrait' else "1.5cm"
            
            # Ajustar estilos CSS dinámicamente
            css_styles = f"""
            <style>
                @page {{
                    size: {page_size};
                    margin: {margin};
                    @frame footer {{
                        -pdf-frame-content: footerContent;
                        bottom: 0.5cm;
                        height: 1cm;
                    }}
                }}
                
                body {{
                    font-family: {PDF_FONT_FAMILY};
                    font-size: {PDF_FONT_SIZE_BODY}pt;
                    line-height: {PDF_LINE_HEIGHT};
                    color: {PDF_COLOR_BODY};
                }}
                
                h1 {{
                    color: {PDF_COLOR_TITLE};
                    font-size: {PDF_FONT_SIZE_TITLE}pt;
                    border-bottom: 2px solid {PDF_COLOR_ACCENT};
                    margin-top: 0;
                    padding-bottom: 10px;
                }}
                
                h2 {{
                    color: {PDF_COLOR_H2};
                    font-size: {PDF_FONT_SIZE_H2}pt;
                    margin-top: 15px;
                    border-bottom: 1px solid #ddd;
                }}
                
                h3 {{
                    color: {PDF_COLOR_H3};
                    font-size: {PDF_FONT_SIZE_H3}pt;
                    margin-top: 12px;
                }}
                
                p {{
                    margin-bottom: 8px;
                    text-align: justify;
                }}
                
                ul, ol {{
                    margin-top: 5px;
                    margin-bottom: 10px;
                    padding-left: 20px;
                }}
                
                li {{
                    margin-bottom: 4px;
                }}
                
                blockquote {{
                    border-left: 4px solid {PDF_COLOR_ACCENT};
                    padding-left: 10px;
                    margin-left: 5px;
                    font-style: italic;
                    background-color: #f5f5f5;
                }}
                
                code {{
                    font-family: {PDF_FONT_FAMILY_CODE};
                    background-color: #f0f0f0;
                    padding: 1px 3px;
                }}
                
                pre {{
                    font-family: {PDF_FONT_FAMILY_CODE};
                    background-color: #f0f0f0;
                    padding: 10px;
                    white-space: pre-wrap;
                    font-size: 8pt;
                }}
                
                /* Los estilos de tabla se aplican inline en _md_to_html */
                
                .header {{
                    text-align: center;
                    margin-bottom: 20px;
                    border-bottom: 3px solid {PDF_COLOR_ACCENT};
                    padding-bottom: 10px;
                }}
                
                .metadata {{
                    color: {PDF_COLOR_METADATA};
                    font-size: {PDF_FONT_SIZE_METADATA}pt;
                }}
                
                .footer {{
                    color: {PDF_COLOR_METADATA};
                    font-size: 8pt;
                    text-align: center;
                }}
            </style>
            """
            
            full_html = f"""
            <!DOCTYPE html>
            <html>
            <head>
                <meta charset="UTF-8">
                <title>{title}</title>
                {css_styles}
            </head>
            <body>
                <div class="header">
                    <h1>{title}</h1>
                    <div class="metadata">
                        <p>Fecha: {date_str}</p>
                        {f'<p>Grabación: {recording_name}</p>' if recording_name else ''}
                    </div>
                </div>
                
                <div class="content">
                    {html_content}
                </div>
                
                <div id="footerContent" class="footer">
                    Generado por MeetingsSummarizer - {datetime.now().strftime('%Y-%m-%d %H:%M')}
                </div>
            </body>
            </html>
            """
            
            buffer = BytesIO()
            pisa_status = pisa.CreatePDF(full_html, dest=buffer, encoding='UTF-8')
            
            if pisa_status.err:
                raise RuntimeError(f"Error xhtml2pdf status: {pisa_status.err}")
                
            buffer.seek(0)
            return buffer.getvalue()

        # INTENTO 1: Vertical (Portrait) con márgenes reducidos
        try:
            return generate_pdf_bytes('portrait')
        except Exception as e:
            logger.warning(f"Fallo generación PDF vertical: {e}. Intentando horizontal.")
            
            # INTENTO 2: Horizontal (Landscape) - Mejor para tablas anchas
            try:
                return generate_pdf_bytes('landscape')
            except Exception as e2:
                logger.error(f"Fallo generación PDF horizontal: {e2}. Usando fallback sin tablas.")
                
                # INTENTO 3: Fallback final (Sin tablas)
                # Recalcular HTML sin tablas para asegurar que el usuario reciba ALGO
                try:
                    html_content_no_tables = re.sub(r'<table.*?>.*?</table>', '<p style="color:red; font-style:italic;">[La tabla no se pudo renderizar en este formato. Por favor consulte la versión Web o DOCX]</p>', self._md_to_html(markdown_text), flags=re.DOTALL)
                    
                    # Usamos una versión muy simple del generador
                    buffer = BytesIO()
                    pisa.CreatePDF(f"<html><body><h1>{title}</h1>{html_content_no_tables}</body></html>", dest=buffer, encoding='UTF-8')
                    buffer.seek(0)
                    return buffer.getvalue()
                except Exception as e3:
                    raise RuntimeError(f"Error crítico generando PDF: {e3}")
    
    def _to_txt(
        self,
        markdown_text: str,
        title: str,
        metadata: Dict[str, Any]
    ) -> bytes:
        """Convierte Markdown a texto plano."""
        # Remover sintaxis Markdown
        text = markdown_text
        
        # Remover encabezados manteniendo el texto
        text = re.sub(r'^#{1,6}\s+', '', text, flags=re.MULTILINE)
        
        # Remover énfasis
        text = re.sub(r'\*\*([^*]+)\*\*', r'\1', text)  # Bold
        text = re.sub(r'\*([^*]+)\*', r'\1', text)      # Italic
        text = re.sub(r'`([^`]+)`', r'\1', text)        # Code
        
        # Remover links, mantener texto
        text = re.sub(r'\[([^\]]+)\]\([^)]+\)', r'\1', text)
        
        # Limpiar listas
        text = re.sub(r'^[-*]\s+', '• ', text, flags=re.MULTILINE)
        
        # Header
        date_str = metadata.get('date', datetime.now().strftime('%Y-%m-%d'))
        recording_name = metadata.get('recording_name', '')
        
        header = f"""{'=' * 60}
{title.upper()}
{'=' * 60}
Fecha: {date_str}
"""
        if recording_name:
            header += f"Grabación: {recording_name}\n"
        header += f"{'=' * 60}\n\n"
        
        footer = f"\n\n{'=' * 60}\nGenerado por MeetingsSummarizer - {datetime.now().strftime('%Y-%m-%d %H:%M')}\n"
        
        full_text = header + text + footer
        return full_text.encode('utf-8')


# ═══════════════════════════════════════════════════════════════════════════════
# FUNCIONES DE UTILIDAD
# ═══════════════════════════════════════════════════════════════════════════════

def check_dependencies() -> Dict[str, bool]:
    """Verifica qué dependencias están instaladas."""
    return {
        'docx': DOCX_AVAILABLE,
        'markdown': MARKDOWN_AVAILABLE,
        'xhtml2pdf': XHTML2PDF_AVAILABLE
    }


def install_instructions() -> str:
    """Retorna instrucciones de instalación para dependencias faltantes."""
    deps = check_dependencies()
    missing = [k for k, v in deps.items() if not v]
    
    if not missing:
        return "Todas las dependencias están instaladas."
    
    instructions = "Dependencias faltantes:\n\n"
    
    if 'docx' in missing:
        instructions += "pip install python-docx\n"
    if 'markdown' in missing:
        instructions += "pip install markdown\n"
    if 'xhtml2pdf' in missing:
        instructions += "pip install xhtml2pdf\n"
    
    return instructions
