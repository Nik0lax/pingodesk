# Padrão visual do Pingo Desk

- Novos indicadores da barra superior devem seguir os ícones de bateria, Wi-Fi, volume e Bluetooth. Use glifos monocromáticos, sem fundo permanente, com traço arredondado, proporções equivalentes e sombra discreta adaptada ao tema.
- Para glifos desenhados em pixmap, reutilize `status_icon_with_shadow`. Percentuais devem usar a mesma tipografia, o mesmo alinhamento e o mesmo espaçamento da bateria do computador. Use cor de alerta apenas para estados que precisem de atenção.
- Na barra superior translúcida, aplique a sombra no glifo ou no rótulo. Valide a repintura ao mostrar, esconder ou redimensionar indicadores para evitar contornos duplicados.

## Otimização

- Toda otimização deve preservar as funcionalidades existentes e seus comportamentos esperados. Reduzir o consumo de recursos não justifica desativar, remover ou limitar um recurso que já funciona.
- Valide os fluxos afetados antes de concluir a mudança. Se houver um compromisso inevitável entre desempenho e funcionalidade, consulte o usuário antes de alterar o comportamento.
