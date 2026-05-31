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
