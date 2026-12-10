from django.core.files.uploadhandler import MemoryFileUploadHandler, StopUpload

MAX_UPLOAD_SIZE = 10 * 1024 * 1024


class LimitedMemoryUploadHandler(MemoryFileUploadHandler):
    """Keep workbook uploads in memory and stop files above the size limit."""

    def handle_raw_input(self, input_data, META, content_length, boundary, encoding=None):
        self.activated = True
        self.oversized = False

    def receive_data_chunk(self, raw_data, start):
        if start + len(raw_data) > MAX_UPLOAD_SIZE:
            self.oversized = True
            raise StopUpload(connection_reset=False)
        return super().receive_data_chunk(raw_data, start)
