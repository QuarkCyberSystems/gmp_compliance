import base64
import io


def qr_data_url(data, box_size=4, border=1):
	"""Return a base64 data URL (image/png) for a QR code of `data`.
	Used inside Print Format Jinja: <img src="{{ qr_data_url(value) }}" />.
	"""
	if not data:
		return ""
	try:
		import qrcode
	except ImportError:
		return ""
	img = qrcode.make(str(data), box_size=box_size, border=border)
	buf = io.BytesIO()
	img.save(buf, format="PNG")
	return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode("ascii")


# ---------------------------------------------------------------------------
# Dutch / European label formatting — the FAL labels (intermediate, weighing,
# shipping) print in Dutch with European number/date conventions. These helpers
# are passed into the Label Print Ledger Jinja render context.
# ---------------------------------------------------------------------------

# Dutch month abbreviations as used on the FAL labels (e.g. "23 OKT 2024 14:40").
NL_MONTHS = ["", "JAN", "FEB", "MRT", "APR", "MEI", "JUN", "JUL", "AUG", "SEP", "OKT", "NOV", "DEC"]

# Dutch name infixes (tussenvoegsels) kept lowercase in initials, so
# "Klaas van der Wijk" -> "KvdW" (matches the "Label geprint door  KvdW" mockup).
NL_INFIXES = {
	"van", "von", "de", "den", "der", "het", "ten", "ter", "te", "tot",
	"op", "aan", "in", "uit", "bij", "'t", "'s", "vande", "vanden", "vander",
}


def _to_datetime(value):
	if not value:
		return None
	if not isinstance(value, str):
		return value
	from frappe.utils import get_datetime
	try:
		return get_datetime(value)
	except Exception:
		return None


def fmt_nl_date(value):
	"""Date in the FAL label style: 2024-10-23 -> '23 OKT 2024'."""
	dt = _to_datetime(value)
	if not dt:
		return ""
	return "{:02d} {} {}".format(dt.day, NL_MONTHS[dt.month], dt.year)


def fmt_nl_datetime(value):
	"""Datetime in the FAL label style: 2024-10-23 14:40 -> '23 OKT 2024 14:40'."""
	dt = _to_datetime(value)
	if not dt:
		return ""
	return "{:02d} {} {} {:02d}:{:02d}".format(dt.day, NL_MONTHS[dt.month], dt.year, dt.hour, dt.minute)


def fmt_eu_int(value):
	"""Integer grouped European-style with a dot: 1000000 -> '1.000.000'."""
	try:
		n = int(round(float(value)))
	except (TypeError, ValueError):
		return ""
	return "{:,}".format(n).replace(",", ".")


def fmt_eu_dec(value, precision=2):
	"""European decimal: comma decimal separator, dot thousands separator, trailing
	zeros trimmed. 14.98 -> '14,98'; 350 -> '350'; 1234.5 -> '1.234,5'."""
	if value in (None, ""):
		return ""
	try:
		n = float(value)
	except (TypeError, ValueError):
		return ""
	whole, _, frac = "{:,.{}f}".format(n, precision).partition(".")
	whole = whole.replace(",", ".")
	frac = frac.rstrip("0")
	return "{},{}".format(whole, frac) if frac else whole


def fmt_mm_yy(value):
	"""Month/year variant printed next to MNF/EXP on the receiving label: 2026-07-15 -> '07/26'."""
	dt = _to_datetime(value)
	if not dt:
		return ""
	return "{:02d}/{:02d}".format(dt.month, dt.year % 100)


def fmt_dmy(value):
	"""Date as DD/MM/YYYY (FAL receiving-label print-date convention): 2026-07-15 -> '15/07/2026'."""
	dt = _to_datetime(value)
	if not dt:
		return ""
	return "{:02d}/{:02d}/{}".format(dt.day, dt.month, dt.year)


def fmt_dmy_datetime_tz(value):
	"""Datetime as 'DD/MM/YYYY HH:MM TZ' (Testing 18.03.26: printed datetime must carry the
	timezone). Naive values are interpreted in the site's system timezone."""
	dt = _to_datetime(value)
	if not dt:
		return ""
	tz_abbr = ""
	try:
		import pytz
		from frappe.utils import get_system_timezone
		tz = pytz.timezone(get_system_timezone())
		localized = tz.localize(dt) if dt.tzinfo is None else dt.astimezone(tz)
		tz_abbr = localized.strftime("%Z")
	except Exception:
		pass
	base = "{:02d}/{:02d}/{} {:02d}:{:02d}".format(dt.day, dt.month, dt.year, dt.hour, dt.minute)
	return "{} {}".format(base, tz_abbr).strip()


def user_initials(full_name):
	"""Dutch-style initials with infixes kept lowercase:
	'Klaas van der Wijk' -> 'KvdW'."""
	if not full_name:
		return ""
	out = []
	for part in str(full_name).split():
		if not part:
			continue
		out.append(part[0].lower() if part.lower() in NL_INFIXES else part[0].upper())
	return "".join(out)
