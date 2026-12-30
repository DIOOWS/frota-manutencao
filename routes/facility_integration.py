"""Opt-in, server-to-server Facility maintenance projection (pilot)."""
import hmac
import json
import os
from datetime import date

from flask import Blueprint, jsonify, request
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from database import db
from models.cliente import Cliente
from models.manutencao import Manutencao

facility_integration_bp = Blueprint("facility_integration", __name__)

class FacilityMaintenanceLink(db.Model):
    """Separate link table: never match or overwrite legacy maintenance by OS alone."""
    __tablename__ = "facility_maintenance_links"
    source_id = db.Column(db.String(128), primary_key=True)
    client_ref = db.Column(db.String(128), nullable=False)
    client_id = db.Column(db.Integer, nullable=False)
    maintenance_id = db.Column(db.Integer, db.ForeignKey("manutencoes.id"), unique=True, nullable=False)
    revision = db.Column(db.BigInteger, nullable=False)

ACTIVE = {"Aguardando avaliação", "Aguardando realizar orçamento", "Aguardando aprovação",
          "Aprovado", "Aguardando peças", "Em serviço", "Pronto para retirada"}
STATUS = {**dict.fromkeys(ACTIVE, "ANDAMENTO"), "Entregue": "FINALIZADO", "Cancelada": "CANCELADA"}
KEYS = {"source_id", "client_ref", "revision", "os", "entry", "closed", "status", "plate",
        "fleet", "km"}

def clean_text(value, limit, required=False):
    if value is None and not required:
        return None
    if not isinstance(value, str) or len(value) > limit:
        raise ValueError("invalid_text")
    cleaned = " ".join(value.split())
    if required and not cleaned:
        raise ValueError("missing_text")
    return cleaned or None

def parse_day(value, required=False):
    if value is None and not required:
        return None
    if not isinstance(value, str) or len(value) != 10:
        raise ValueError("invalid_date")
    parsed = date.fromisoformat(value)
    if parsed.isoformat() != value:
        raise ValueError("invalid_date")
    return parsed

def validate_payload(data):
    if not isinstance(data, dict) or set(data) - KEYS:
        raise ValueError("invalid_fields")
    source_id = clean_text(data.get("source_id"), 128, True)
    client_ref = clean_text(data.get("client_ref"), 128, True)
    revision = data.get("revision")
    if type(revision) is not int or not 0 <= revision <= 9223372036854775807:
        raise ValueError("invalid_revision")
    order_number = clean_text(data.get("os"), 50, True)
    entry = parse_day(data.get("entry"), True)
    closed = parse_day(data.get("closed"))
    status = clean_text(data.get("status"), 64, True)
    if status not in STATUS or (closed and closed < entry):
        raise ValueError("invalid_status_or_dates")
    if (status in ACTIVE and closed is not None) or (status not in ACTIVE and closed is None):
        raise ValueError("inconsistent_closure")
    plate = clean_text(data.get("plate"), 20)
    fleet = clean_text(data.get("fleet"), 100)
    if not (plate or fleet):
        raise ValueError("vehicle_required")
    km = clean_text(data.get("km"), 50)
    return source_id, client_ref, revision, {
        "os": order_number, "data": entry, "data_saida": closed,
        "dtm": max((closed-entry).days, 1) if closed else None,
        "status": STATUS[status], "placa": plate.upper() if plate else None,
        "numero_frota": fleet, "km_entrada": km,
    }

def normalize_client(name):
    return " ".join((name or "").split()).upper()

@facility_integration_bp.post("/api/integrations/facility/v1/maintenance")
def receive_maintenance():
    token = os.environ.get("FACILITY_INTEGRATION_TOKEN", "")
    if os.environ.get("FACILITY_INTEGRATION_ENABLED") != "1" or len(token) < 32:
        return jsonify(error="integration_disabled"), 503
    expected = ("Bearer " + token).encode("utf-8")
    if not hmac.compare_digest(request.headers.get("Authorization", "").encode("utf-8"), expected):
        return jsonify(error="unauthorized"), 401
    if not request.is_json:
        return jsonify(error="json_required"), 415
    if request.content_length is None or request.content_length > 16384:
        return jsonify(error="invalid_size"), 413
    try:
        source_id, client_ref, revision, fields = validate_payload(request.get_json(silent=True))
        mapping = json.loads(os.environ.get("FACILITY_CLIENT_MAP", "{}"))
        if not isinstance(mapping, dict):
            raise ValueError("invalid_mapping")
    except (ValueError, TypeError):
        return jsonify(error="invalid_payload_or_mapping"), 400
    client_id = mapping.get(client_ref)
    if type(client_id) is not int or client_id <= 0:
        return jsonify(error="unmapped_client"), 422
    try:
        # The existing portal identifies clients by name. Reject ambiguous names.
        client = db.session.get(Cliente, client_id)
        if client is None:
            return jsonify(error="unknown_client"), 422
        canonical_name = normalize_client(client.nome)
        if not canonical_name or sum(normalize_client(c.nome) == canonical_name for c in Cliente.query.all()) != 1:
            return jsonify(error="ambiguous_client"), 409

        link = db.session.query(FacilityMaintenanceLink).filter_by(source_id=source_id).with_for_update().first()
        if link is not None:
            if link.client_id != client_id or link.client_ref != client_ref:
                return jsonify(error="client_change_requires_review"), 409
            maintenance = db.session.get(Manutencao, link.maintenance_id)
            if maintenance is None or normalize_client(maintenance.cliente) != canonical_name:
                return jsonify(error="linked_record_requires_review"), 409
            if revision <= link.revision:
                return jsonify(result="already_received"), 200
            if maintenance.os != fields["os"]:
                return jsonify(error="order_number_change_requires_review"), 409
        else:
            # Do not attach to an existing/manual maintenance without explicit reconciliation.
            if Manutencao.query.filter_by(os=fields["os"]).first():
                return jsonify(error="existing_os_requires_review"), 409
            maintenance = Manutencao(cliente=canonical_name)
            db.session.add(maintenance)
            link = None

        for key, value in fields.items():
            setattr(maintenance, key, value)
        db.session.flush()
        if link is None:
            db.session.add(FacilityMaintenanceLink(source_id=source_id, client_ref=client_ref,
                client_id=client_id, maintenance_id=maintenance.id, revision=revision))
        else:
            link.revision = revision
        db.session.commit()
        return jsonify(result="saved"), 200
    except IntegrityError:
        db.session.rollback()
        return jsonify(error="conflict_retry"), 409
    except SQLAlchemyError:
        db.session.rollback()
        return jsonify(error="storage_unavailable"), 503
