"""Punto de entrada compatible: re-exporta los clientes."""
from clients import (EMTClient, CRTMWidgetsClient, CRTMGTFSClient,
                     CRTMNewsClient)

__all__ = ["EMTClient", "CRTMWidgetsClient", "CRTMGTFSClient", "CRTMNewsClient"]
