# Política de Segurança da Informação do Mark CRM

**Versão:** 1.0 · **Documento:** final · **Vigência:** a partir da publicação

Esta política descreve, em linguagem simples, as principais medidas usadas para proteger o Mark CRM e os dados tratados por conta dos clientes.

## 1. Separação entre clientes e infraestrutura

Cada Cliente recebe uma instância própria do Mark CRM, com container, rede e diretório de dados separados dos demais clientes. A infraestrutura física, incluindo servidor, disco e camada de entrada web, pode ser compartilhada. Essa separação reduz o risco de um cliente acessar os dados de outro, mas não significa que cada cliente tenha um servidor físico exclusivo.

## 2. Conexões e armazenamento

As conexões públicas do serviço usam HTTPS, que protege os dados enquanto trafegam entre o navegador e o serviço. O acesso administrativo à infraestrutura é restrito a pessoas autorizadas e a tarefas que precisam desse acesso. No painel, o Cliente pode criar usuários, atribuir permissões por função e revogar acessos da própria equipe.

As senhas são guardadas como hashes com salt, não como texto legível. Cópias de segurança são produzidas diariamente e mantidas separadas por Cliente. A retenção local padrão é de sete dias. Se uma conta for excluída, cópias ou snapshots remanescentes que contenham seus dados são removidos em até 30 dias após a exclusão. O envio para um destino externo de backup é opcional e só ocorre quando configurado.

## 3. Registros, atualizações e monitoramento

O serviço registra eventos necessários para investigar acessos e alterações importantes, como entradas, tentativas recusadas, mudanças de senha e administração de usuários. O histórico de atividades do painel não inclui senhas, chaves de API nem o texto das conversas e fica disponível por até 90 dias.

A operação acompanha verificações periódicas de saúde do serviço e do uso de recursos. A infraestrutura recebe atualizações de segurança automáticas; mudanças que exigem reinício são tratadas em janela de manutenção. As instâncias e a camada de entrada são atualizadas conforme o processo operacional do serviço.

## 4. Incidentes de segurança

Quando identificar um incidente que possa afetar dados pessoais tratados em nome do Cliente, a MarkCloud inicia a contenção e a apuração e avisa o Cliente controlador sem demora injustificada, pelo botão de Suporte dentro do painel ou pelo canal de atendimento do site crm.markcloud.com.br. A MarkCloud fornece as informações disponíveis e atualiza o Cliente conforme a apuração avançar.

O Cliente, como controlador dos dados que insere no painel, avalia e realiza as comunicações à ANPD e às pessoas afetadas exigidas pela LGPD. A regra geral da Resolução CD/ANPD nº 15/2024 prevê até três dias úteis para o controlador comunicar incidente que possa causar risco ou dano relevante, ressalvadas regras específicas e o prazo em dobro aplicável a agentes de pequeno porte quando cabível. A MarkCloud fornece informações ao Cliente tão logo seja razoavelmente possível, para permitir que ele cumpra o prazo aplicável.

Para dados em que a MarkCloud seja controladora, ela própria avalia e realiza as comunicações exigidas pela lei.

## 5. Limites e responsabilidades

Nenhuma medida elimina todos os riscos. O Cliente também deve usar senhas fortes e exclusivas, conceder somente as permissões necessárias e proteger aparelhos, caixas de e-mail e contas de serviços de terceiros conectados. A conexão de WhatsApp por biblioteca não oficial tem os riscos descritos nos Termos de Uso.

## 6. Contato e revisão

Para informar suspeita de incidente ou pedir informações de segurança, use o botão de Suporte dentro do painel ou o canal de atendimento do site crm.markcloud.com.br. Esta política será revista quando houver mudanças relevantes no serviço ou nos controles de segurança.

**Referências:** [Resolução CD/ANPD nº 15/2024, Regulamento de Comunicação de Incidente de Segurança](https://www.gov.br/anpd/pt-br/canais_atendimento/agente-de-tratamento/comunicado-de-incidente-de-seguranca-cis); [Lei nº 13.709/2018 (LGPD)](https://planalto.gov.br/ccivil_03/_ato2015-2018/2018/lei/l13709compilado.htm).
