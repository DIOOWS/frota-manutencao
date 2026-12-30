# Piloto: recebimento de OS do Facility

Esta API fica desativada por padrão. Não alterar a produção até homologar o receptor, o cliente emissor, os vínculos e o fluxo de atualização.

- Rota: POST /api/integrations/facility/v1/maintenance
- Authorization: Bearer <token exclusivo de integração, mínimo 32 caracteres>
- FACILITY_INTEGRATION_ENABLED=1 somente em ambiente controlado.
- FACILITY_CLIENT_MAP: objeto JSON que associa o identificador estável do cliente de origem ao ID do cliente no Easy Control. Sem correspondência, a API rejeita. Nunca adivinhar pelo nome.
- O vínculo source_id/revision é persistido em uma tabela separada. Reenvios da mesma revisão não duplicam registros e revisões antigas não sobrescrevem novas.
- Uma OS já existente sem vínculo não é sobrescrita. Mudanças de cliente ou número de OS exigem conciliação manual.
- O envio deve ocorrer somente depois de confirmação da OS no sistema de origem e nunca dentro da transação de gravação da oficina. Recomendável fila durável com tentativa posterior.
- Campos aceitos: source_id, client_ref, revision, os, entry, closed, status, plate, fleet, km. Datas YYYY-MM-DD; closed nulo em andamento; placa ou frota obrigatória.
- Aguardando avaliação/orçamento/aprovação/peças, aprovado, em serviço e pronto: ANDAMENTO. Entregue: FINALIZADO. Cancelada: CANCELADA. O formulário legado e indicadores ainda precisam ser homologados para cancelamento.
- Fotos, vídeos, causas, problemas, tipo de serviço/atendimento/manutenção, laudo e dados financeiros ficam fora do piloto. Fotos requerem autorização por cliente e mecanismo próprio de transferência, sem URLs temporárias públicas.
- O cadastro atual de clientes usa o nome para filtrar a visualização; nomes ambíguos são bloqueados. Validar usuários de dois clientes distintos antes de liberar.
- Teste unitário: python -m unittest discover -s tests -p test_facility_integration.py -v
- Homologação pendente: criação da tabela de vínculo, reenvio concorrente, conflitos de OS legada, revisões fora de ordem, cancelamento, autenticação e isolamento de clientes em PostgreSQL; depois simular o envio a partir de uma OS de teste.
