import unittest
from datetime import date

from routes.facility_integration import validate_payload

class TestFacilityProjection(unittest.TestCase):
    def payload(self, **updates):
        return dict({"source_id": "sample-order", "client_ref": "sample-client",
                     "revision": 5, "os": "1047", "entry": "2026-12-30",
                     "status": "Em serviço", "fleet": "05"}, **updates)

    def test_active_order(self):
        source, client, revision, fields = validate_payload(self.payload())
        self.assertEqual((source, client, revision), ("sample-order", "sample-client", 5))
        self.assertEqual(fields["status"], "ANDAMENTO")
        self.assertEqual(fields["data"], date(2026, 12, 30))
        self.assertIsNone(fields["dtm"])

    def test_finished(self):
        _, _, _, fields = validate_payload(self.payload(status="Entregue", closed="2026-12-30"))
        self.assertEqual(fields["status"], "FINALIZADO")
        self.assertEqual(fields["dtm"], 1)

    def test_canceled(self):
        _, _, _, fields = validate_payload(self.payload(status="Cancelada", closed="2026-12-30"))
        self.assertEqual(fields["status"], "CANCELADA")

    def test_refuses_invalid_input(self):
        for updates in ({"revision": True}, {"revision": -1}, {"client_ref": ""},
                        {"closed": "2026-12-29"}, {"status": "unknown"},
                        {"status": "Entregue"}, {"closed": "2026-12-30"},
                        {"fleet": None}, {"plate": "x"*21}, {"internalNotes": "private"},
                        {"entry": "20261230"}, {"fees": 500}):
            with self.subTest(updates=updates), self.assertRaises(ValueError):
                validate_payload(self.payload(**updates))

if __name__ == "__main__":
    unittest.main()
