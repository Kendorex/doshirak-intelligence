"""Import T-Bank exports; all monetary calculations use integer kopecks."""
import csv
import io
import zipfile
from dataclasses import asdict, dataclass
from datetime import datetime
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from pathlib import Path

MAX_BYTES = 8 * 1024 * 1024
MAX_ROWS = 50_000


@dataclass(frozen=True)
class Transaction:
    date: str
    amount: int
    category: str
    merchant: str
    transfer: bool


@dataclass
class Statement:
    filename: str
    transactions: list[Transaction]
    skipped: int = 0

    def to_dict(self):
        return asdict(self)

    @classmethod
    def from_dict(cls, data):
        return cls(data['filename'], [Transaction(**t) for t in data['transactions']], data['skipped'])


def money(value) -> int:
    text = str(value).strip().replace('\xa0', '').replace(' ', '').replace(',', '.')
    try:
        number = Decimal(text)
        if not number.is_finite() or abs(number) > 1_000_000_000:
            raise ValueError('Недопустимая сумма.')
        return int((number * 100).quantize(Decimal('1'), rounding=ROUND_HALF_UP))
    except (InvalidOperation, ValueError, OverflowError) as exc:
        raise ValueError('Не удалось прочитать сумму операции.') from exc


def _read_rows(data: bytes, suffix: str):
    if suffix == '.xlsx':
        from openpyxl import load_workbook
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as archive:
                if sum(x.file_size for x in archive.infolist()) > 60 * 1024 * 1024:
                    raise ValueError('Распакованный Excel слишком большой.')
            workbook = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
            try:
                sheet = workbook.active
                for i, row in enumerate(sheet.iter_rows(values_only=True)):
                    if i > MAX_ROWS + 30:
                        raise ValueError('В файле слишком много строк.')
                    yield list(row)
            finally:
                workbook.close()
        except (zipfile.BadZipFile, KeyError) as exc:
            raise ValueError('Повреждённый файл Excel.') from exc
    elif suffix == '.csv':
        for encoding in ('utf-8-sig', 'cp1251'):
            try:
                text = data.decode(encoding)
                break
            except UnicodeDecodeError:
                continue
        else:
            raise ValueError('Неизвестная кодировка CSV.')
        # T-Bank uses semicolons and a decimal comma. Accept tab/comma exports too.
        header_line = next((line for line in text.splitlines() if 'Дата операции' in line), '')
        delimiter = max((';', '\t', ','), key=header_line.count)
        yield from csv.reader(io.StringIO(text), delimiter=delimiter)
    else:
        raise ValueError('Загрузите CSV или XLSX из Т-Банка. Старый XLS сохраните как XLSX.')


def parse_statement(data: bytes, filename: str) -> Statement:
    if not data or len(data) > MAX_BYTES:
        raise ValueError('Файл должен быть непустым и не больше 8 МБ.')
    rows = iter(_read_rows(data, Path(filename).suffix.lower()))
    header = None
    for _ in range(30):
        row = next(rows, [])
        if not row:
            continue
        labels = [str(x or '').strip() for x in row]
        if 'Дата операции' in labels:
            header = labels
            break
    if header is None:
        raise ValueError('Не найден заголовок «Дата операции» в выгрузке Т-Банка.')
    amount_key = next((k for k in ('Сумма в валюте счёта', 'Сумма платежа', 'Сумма операции') if k in header), None)
    currency_key = next((k for k in ('Валюта счёта', 'Валюта платежа', 'Валюта операции') if k in header), None)
    if not amount_key or not currency_key:
        raise ValueError('В выписке нужны столбцы суммы и валюты.')
    transactions, skipped = [], 0
    for index, row in enumerate(rows, 1):
        if index > MAX_ROWS:
            raise ValueError('В файле слишком много строк.')
        if not any(x is not None and str(x).strip() for x in row):
            continue
        item = dict(zip(header, row))
        status = str(item.get('Статус', 'OK') or '').strip().casefold()
        currency = str(item.get(currency_key, '')).strip().upper()
        counted = str(item.get('Учёт в аналитике', 'Да')).strip().casefold()
        if status not in ('ok', 'ок', 'исполнено', 'успешно') or currency not in ('RUB', 'RUR', '₽') or counted == 'нет':
            skipped += 1
            continue
        try:
            value = item['Дата операции']
            date = value if isinstance(value, datetime) else datetime.strptime(str(value).strip()[:10], '%d.%m.%Y')
            amount = money(item.get(amount_key))
        except (ValueError, TypeError) as exc:
            raise ValueError(f'Некорректная дата или сумма в строке данных {index}. Импорт отменён.') from exc
        category = str(item.get('Ваша категория') or item.get('Категория по-умолчанию') or item.get('Категория') or 'Другое').strip()[:100]
        merchant = str(item.get('Описание') or 'Покупка').strip()[:160]
        transfer = 'перевод' in category.casefold() or 'между своими' in merchant.casefold() or 'себе в другой банк' in merchant.casefold()
        # Never persist recipient names or account/card identifiers.
        transactions.append(Transaction(date.date().isoformat(), amount, category, 'Перевод' if transfer else merchant, transfer))
    if not transactions:
        raise ValueError('В файле нет успешных рублёвых операций для анализа.')
    return Statement(Path(filename).name, sorted(transactions, key=lambda t: t.date), skipped)
