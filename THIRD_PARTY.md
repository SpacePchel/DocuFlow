# Источники и условия

Собственная лицензия проекта не выбрана. Версии пакетов зафиксированы в [requirements.txt](requirements.txt) и [package-lock.json](package-lock.json). В архив не входят исполняемые файлы зависимостей, модели OCR, браузер и установленные шрифты. При установке сохраняйте уведомления из дистрибутивов.

| Компонент | Назначение и условия |
|---|---|
| [FastAPI](https://github.com/fastapi/fastapi), [Pydantic](https://github.com/pydantic/pydantic), [SQLAlchemy](https://github.com/sqlalchemy/sqlalchemy), [Alembic](https://github.com/sqlalchemy/alembic) | API и БД, MIT |
| [Starlette](https://github.com/encode/starlette), [Uvicorn](https://github.com/encode/uvicorn), [psutil](https://github.com/giampaolo/psutil) | ASGI и процессы, BSD-3-Clause |
| [PostgreSQL](https://www.postgresql.org/about/licence/), [embedded-postgres](https://github.com/leinelissen/embedded-postgres), [psycopg](https://github.com/psycopg/psycopg) | PostgreSQL License, обёртка MIT, драйвер LGPL-3.0-only. Windows x64 пакет содержит собственные сторонние зависимости |
| [pypdfium2](https://github.com/pypdfium2-team/pypdfium2), [PDFium](https://pdfium.googlesource.com/pdfium/), [PDF.js](https://github.com/mozilla/pdf.js) | Первые два поставляются с уведомлениями BSD, Apache и лицензиями отдельных компонентов. PDF.js использует Apache-2.0 |
| [Pillow](https://github.com/python-pillow/Pillow), [ReportLab](https://www.reportlab.com/) | Поворот и синтетические документы, MIT-CMU и BSD. В примерах используются подмножества Arial из Windows. Файлы шрифта отдельно не распространяются |
| [Tesseract.js](https://github.com/naptha/tesseract.js), [модели](https://github.com/tesseract-ocr/tessdata_fast), [упаковка](https://github.com/naptha/tessdata) | Движок и данные Tesseract под Apache-2.0. npm-пакеты @tesseract.js-data/rus и eng помечены MIT. Используется 4.0.0_best_int |
| [React](https://github.com/facebook/react), [Vite](https://github.com/vitejs/vite), [TypeScript](https://github.com/microsoft/TypeScript), [Lucide](https://github.com/lucide-icons/lucide) | MIT, MIT, Apache-2.0, ISC с уведомлениями Feather |
| [Inter](https://github.com/rsms/inter) через Fontsource | SIL OFL 1.1. Локальный WOFF2, уведомление в пакете |
| [XlsxWriter](https://github.com/jmcnamara/XlsxWriter), [openpyxl](https://openpyxl.readthedocs.io/) | Генерация и независимое чтение, BSD-2-Clause и MIT |
| [Playwright](https://github.com/microsoft/playwright-python), [FFmpeg](https://ffmpeg.org/legal.html) | Автоматизация Apache-2.0. Видеофайл подготовлен установленным FFmpeg с libx264. Конкретная сборка FFmpeg имеет собственные условия. Microsoft Excel и Chrome использованы для локальной проверки |
| [google-auth](https://github.com/googleapis/google-auth-library-python), [Requests](https://github.com/psf/requests), [HTTPX](https://github.com/encode/httpx) | Авторизация и передача данных. Apache-2.0, Apache-2.0 и BSD-3-Clause |
| [pywin32](https://github.com/mhammond/pywin32), [defusedxml](https://github.com/tiran/defusedxml) | Windows DPAPI и обработка XML в XLSX. Лицензия pywin32 и PSF-2.0 |

## Что взято из референсов

В [AI Invoice Processing & Approval Automation](https://github.com/aleksandrkorostashivets/n8n-AI-Invoice-Processing-Approval-Automation) полезно разделение приёма вложений, извлечения, ручного согласования и экспорта. README указывает MIT. Отдельный LICENSE в корне при проверке не найден. Почтовые и облачные подключения не переносились.

В [AI Invoice Processing System](https://github.com/ibam28/ai-invoice-processing) полезна проверяемая граница между HTTP-приёмом, локальным извлечением и структурированным ответом PostgreSQL. Репозиторий содержит MIT LICENSE. Для наших двух форматов хватает координат, локального OCR и правил без LLM. Код и рабочие процессы обоих проектов не копировались и не выполнялись.

## Видеопрезентация

[John Bartmann · Uncle Funkster](https://freemusicarchive.org/music/John_Bartmann/sounds-like-a-dad-band/uncle-funkster/), Sounds Like A Dad Band. Для презентации выполнены монтаж музыкальных фраз до 48 секунд и коррекция уровня громкости.

Music by John Bartmann https://youtube.com/johnbartmannmusic is licensed as CC-BY 4.0

[Условия CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) · [Информация автора](https://johnbartmann.com/faq)

Уведомление относится к музыкальному сопровождению. Лицензия на исходный код проекта отдельно не определена.
