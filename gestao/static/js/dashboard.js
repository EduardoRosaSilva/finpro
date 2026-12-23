function lerJsonScript(elementId, padrao) {
    const el = document.getElementById(elementId);
    if (!el || !el.textContent) return padrao;
    try {
        return JSON.parse(el.textContent);
    } catch (e) {
        return padrao;
    }
}

const dashboardConfig = lerJsonScript('dashboard-config-data', {});


function carregarAnalyticsConsentido() {
    const gaId = String(dashboardConfig.ga_measurement_id || '');
    if (!gaId || window.gaCarregado) return;
    window.gaCarregado = true;
    const s = document.createElement('script');
    s.async = true;
    s.src = 'https://www.googletagmanager.com/gtag/js?id=' + encodeURIComponent(gaId);
    document.head.appendChild(s);
    window.dataLayer = window.dataLayer || [];
    function gtag(){dataLayer.push(arguments);}
    gtag('js', new Date());
    gtag('config', gaId, { 'anonymize_ip': true });
}

function preencherDadosDividaSelecionada(selectEl) {
    const opt = selectEl.options[selectEl.selectedIndex];
    const val = opt.getAttribute('data-valor');
    const cartao = opt.getAttribute('data-cartao');
    const dono = opt.getAttribute('data-dono');
    const inputVal = document.getElementById('inputValorPagarDivida');
    const selCartao = document.getElementById('selectCartaoPagarDivida');
    const selDono = document.getElementById('selectDonoPagarDivida');

    if (val && inputVal) {
        inputVal.value = parseFloat(val.replace(',', '.')).toFixed(2).replace('.', ',');
    }
    if (selCartao && cartao !== null) {
        selCartao.value = cartao;
    }
    if (selDono && dono) {
        selDono.value = dono;
    }
}

function inicializarDashboard() {
    document.querySelectorAll("[data-width]").forEach(function(el) {
        el.style.width = (el.dataset.width || 0) + "%";
    });

    var hoje = new Date().toISOString().split('T')[0];
    document.querySelectorAll('input[type="date"]').forEach(function(input) {
        if (!input.value) { input.value = hoje; }
    });

    // Previsão da fatura conforme data da compra e fechamento
    const cartoesMeta = lerJsonScript('cartoes-meta-data', []);
    const mapCartoes = {};
    cartoesMeta.forEach(c => { mapCartoes[String(c.id)] = c; });

    const inputDataNova = document.getElementById('inputDataCompraNova');
    const selectCartaoNova = document.getElementById('selectCartaoForma');
    const boxAvisoCiclo = document.getElementById('boxAvisoCicloCartao');
    const textoAvisoCiclo = document.getElementById('textoAvisoCicloCartao');

    function atualizarPrevisaoFaturaCartao() {
        if (!inputDataNova || !selectCartaoNova || !boxAvisoCiclo || !textoAvisoCiclo) return;
        const cartaoId = selectCartaoNova.value;
        const dataStr = inputDataNova.value;
        if (!cartaoId || !dataStr || !mapCartoes[cartaoId]) {
            boxAvisoCiclo.style.display = 'none';
            return;
        }
        const c = mapCartoes[cartaoId];
        const partes = dataStr.split('-');
        const anoC = parseInt(partes[0], 10);
        const mesC = parseInt(partes[1], 10);
        const diaC = parseInt(partes[2], 10);

        let mesFat = mesC;
        let anoFat = anoC;
        if (diaC >= c.fechamento) {
            mesFat += 1;
            if (mesFat > 12) { mesFat = 1; anoFat += 1; }
        }

        let mesVenc = mesFat;
        let anoVenc = anoFat;
        if (c.vencimento < c.fechamento) {
            mesVenc += 1;
            if (mesVenc > 12) { mesVenc = 1; anoVenc += 1; }
        }

        const diaVencStr = String(c.vencimento).padStart(2, '0');
        const mesFatStr = String(mesFat).padStart(2, '0');
        const mesVencStr = String(mesVenc).padStart(2, '0');

        boxAvisoCiclo.style.display = 'block';
        textoAvisoCiclo.textContent =
            `${c.nome} (fecha dia ${c.fechamento}): compra em ${String(diaC).padStart(2, '0')}/${String(mesC).padStart(2, '0')} entra na fatura ${mesFatStr}/${anoFat}, vencimento ${diaVencStr}/${mesVencStr}/${anoVenc}.`;
    }

    if (inputDataNova && selectCartaoNova) {
        inputDataNova.addEventListener('change', atualizarPrevisaoFaturaCartao);
        selectCartaoNova.addEventListener('change', atualizarPrevisaoFaturaCartao);
    }

    // Alternância entre Despesa e Pagamento no modal Novo Lançamento
    const selectTipoNovo = document.getElementById('selectTipoNovoLancamento');
    const boxVincularDividaNoModal = document.getElementById('boxVincularDividaNoModal');
    const selectDividaModalTransacao = document.getElementById('selectDividaModalTransacao');
    const inputDescNova = document.getElementById('inputDescricaoNovaTransacao');
    const valorTotalInput = document.getElementById('valorTotalTransacao');

    const boxParcelasNovo = document.getElementById('boxParcelasNovo');
    const boxRecorrenteNovo = document.getElementById('boxRecorrenteNovo');
    const blocoDivisaoNovo = document.getElementById('blocoDivisaoNovo');
    const checkRecorrenteNovo = document.getElementById('checkRecorrente');
    const inputParcelasNovo = document.getElementById('inputParcelas');

    if (selectTipoNovo) {
        selectTipoNovo.addEventListener('change', function() {
            const isPag = this.value === 'PAGAMENTO';
            if (boxVincularDividaNoModal) boxVincularDividaNoModal.style.display = isPag ? 'block' : 'none';
            if (boxParcelasNovo) boxParcelasNovo.style.display = isPag ? 'none' : 'block';
            if (boxRecorrenteNovo) boxRecorrenteNovo.style.display = isPag ? 'none' : 'flex';
            if (blocoDivisaoNovo) blocoDivisaoNovo.style.display = isPag ? 'none' : 'block';
            if (inputDescNova) {
                inputDescNova.placeholder = isPag ? 'Ex: Abatimento de dívida ou pagamento de fatura' : 'Ex: Supermercado';
            }
        });
    }

    if (checkRecorrenteNovo && inputParcelasNovo) {
        checkRecorrenteNovo.addEventListener('change', function() {
            if (this.checked) {
                inputParcelasNovo.value = '1';
                inputParcelasNovo.disabled = true;
            } else {
                inputParcelasNovo.disabled = false;
            }
        });
    }

    document.querySelectorAll('.check-recorrente-edit').forEach(function(chk) {
        const targetId = chk.getAttribute('data-target');
        const targetInput = targetId ? document.getElementById(targetId) : null;
        function syncEditParcelas() {
            if (!targetInput) return;
            if (chk.checked) {
                targetInput.value = '1';
                targetInput.disabled = true;
            } else {
                targetInput.disabled = false;
            }
        }
        syncEditParcelas();
        chk.addEventListener('change', syncEditParcelas);
    });

    // Acessibilidade de teclado (Enter/Espaço) nos itens clicáveis do extrato
    document.querySelectorAll('.item-transacao-lista [role="button"]').forEach(function(rowBtn) {
        rowBtn.addEventListener('keydown', function(e) {
            if (e.key === 'Enter' || e.key === ' ') {
                e.preventDefault();
                this.click();
            }
        });
    });


    // Copiar mensagem de cobrança formatada para a área de transferência
    document.querySelectorAll('.btn-copiar-cobranca').forEach(function(btn) {
        btn.addEventListener('click', function() {
            const texto = this.getAttribute('data-texto') || '';
            if (!texto || !navigator.clipboard) return;
            const botao = this;
            navigator.clipboard.writeText(texto).then(function() {
                const iconeOriginal = botao.querySelector('i');
                const classeAnterior = iconeOriginal ? iconeOriginal.className : 'bi bi-copy';
                if (iconeOriginal) iconeOriginal.className = 'bi bi-check2';
                botao.classList.remove('btn-outline-secondary');
                botao.classList.add('btn-outline-success');
                setTimeout(function() {
                    if (iconeOriginal) iconeOriginal.className = classeAnterior;
                    botao.classList.remove('btn-outline-success');
                    botao.classList.add('btn-outline-secondary');
                }, 1800);
            }).catch(function() {});
        });
    });

    // Preenchimento rápido para pagamento de fatura
    document.querySelectorAll('.btn-quitar-fatura-cartao').forEach(function(btn) {
        btn.addEventListener('click', function(e) {
            e.stopPropagation();
            const cartaoId = this.getAttribute('data-cartao-id');
            const cartaoNome = this.getAttribute('data-cartao-nome') || 'Cartão';
            const saldo = this.getAttribute('data-cartao-saldo');
            const donoId = this.getAttribute('data-dono-id');

            const selDivida = document.getElementById('selectDividaPessoal');
            const inpVal = document.getElementById('inputValorPagarDivida');
            const selDono = document.getElementById('selectDonoPagarDivida');
            const selCartao = document.getElementById('selectCartaoPagarDivida');
            const inpDesc = document.getElementById('inputDescPagarDivida');

            if (selDivida) selDivida.value = '';
            if (inpVal && saldo) inpVal.value = parseFloat(saldo.replace(',', '.')).toFixed(2).replace('.', ',');
            if (selDono && donoId) selDono.value = donoId;
            if (selCartao && cartaoId) selCartao.value = cartaoId;
            if (inpDesc) inpDesc.value = 'Pagamento fatura ' + cartaoNome;

            const modalEl = document.getElementById('modalPagarDividaPessoal');
            if (modalEl) new bootstrap.Modal(modalEl).show();
        });
    });

    // Edição de cartão sem perda de histórico
    document.querySelectorAll('.btn-editar-cartao').forEach(function(btn) {
        btn.addEventListener('click', function() {
            const modalCartaoEl = document.getElementById('modalCartao');
            const instCartao = modalCartaoEl ? bootstrap.Modal.getInstance(modalCartaoEl) : null;
            if (instCartao) instCartao.hide();

            const inpId = document.getElementById('editCartaoId');
            const inpNome = document.getElementById('editCartaoNome');
            const inpFech = document.getElementById('editCartaoFechamento');
            const inpVenc = document.getElementById('editCartaoVencimento');

            if (inpId) inpId.value = this.getAttribute('data-cartao-id') || '';
            if (inpNome) inpNome.value = this.getAttribute('data-cartao-nome') || '';
            if (inpFech) inpFech.value = this.getAttribute('data-cartao-fechamento') || '25';
            if (inpVenc) inpVenc.value = this.getAttribute('data-cartao-vencimento') || '5';

            const modalEditEl = document.getElementById('modalEditarCartao');
            if (modalEditEl) new bootstrap.Modal(modalEditEl).show();
        });
    });

    // Guia de uso e histórico de atualizações
    const tutorialPayload = lerJsonScript('tutorial-payload-data', {});
    const versaoAtualApp = String(tutorialPayload.versao_atual || '2.2.0');
    const passosTutorial = Array.isArray(tutorialPayload.passos) ? tutorialPayload.passos : [];
    const listaNovidades = Array.isArray(tutorialPayload.novidades) ? tutorialPayload.novidades : [];
    const chaveUserSuffix = String(dashboardConfig.username || '');
    const KEY_TUTORIAL_VISTO = 'finpro_tutorial_visto_' + chaveUserSuffix;
    const KEY_VERSAO_VISTA = 'finpro_versao_vista_' + chaveUserSuffix;

    const modalAjudaEl = document.getElementById('modalCentralAjuda');
    const btnAbrirAjuda = document.getElementById('btnAbrirAjuda');
    const dotNovidade = document.getElementById('dotNovidadeNaoLida');
    const tabBtnGuia = document.getElementById('tabBtnGuia');
    const tabBtnNovidades = document.getElementById('tabBtnNovidades');
    const painelGuia = document.getElementById('painelGuiaApp');
    const painelNovidades = document.getElementById('painelNovidadesApp');
    const btnTutAnt = document.getElementById('btnTutorialAnterior');
    const btnTutProx = document.getElementById('btnTutorialProximo');
    const btnTutPular = document.getElementById('btnTutorialPular');
    const btnDestacar = document.getElementById('btnDestacarSecao');
    const btnNovVerGuia = document.getElementById('btnNovidadesVerGuia');
    const btnNovEntendi = document.getElementById('btnNovidadesEntendi');

    let indicePassoAtual = 0;

    function marcarTudoComoVisto() {
        localStorage.setItem(KEY_TUTORIAL_VISTO, 'true');
        localStorage.setItem(KEY_VERSAO_VISTA, versaoAtualApp);
        if (dotNovidade) dotNovidade.style.display = 'none';
    }

    function alternarAbaAjuda(aba) {
        const mostrarGuia = aba === 'guia';
        if (painelGuia) painelGuia.style.display = mostrarGuia ? 'block' : 'none';
        if (painelNovidades) painelNovidades.style.display = mostrarGuia ? 'none' : 'block';
        if (tabBtnGuia) {
            tabBtnGuia.className = mostrarGuia ? 'btn btn-primary help-tab-btn' : 'btn btn-outline-secondary help-tab-btn';
            tabBtnGuia.setAttribute('aria-selected', mostrarGuia ? 'true' : 'false');
        }
        if (tabBtnNovidades) {
            tabBtnNovidades.className = mostrarGuia ? 'btn btn-outline-secondary help-tab-btn' : 'btn btn-primary help-tab-btn';
            tabBtnNovidades.setAttribute('aria-selected', mostrarGuia ? 'false' : 'true');
        }
    }

    function renderizarPassoTutorial(idx) {
        if (!passosTutorial.length) return;
        indicePassoAtual = Math.max(0, Math.min(passosTutorial.length - 1, idx));
        const passo = passosTutorial[indicePassoAtual];

        const contEl = document.getElementById('tutorialContador');
        const barraEl = document.getElementById('tutorialBarraProgresso');
        const titEl = document.getElementById('tutorialPassoTitulo');
        const resEl = document.getElementById('tutorialPassoResumo');
        const listEl = document.getElementById('tutorialPassoLista');

        if (contEl) contEl.textContent = `Passo ${indicePassoAtual + 1} de ${passosTutorial.length}`;
        if (barraEl) barraEl.style.width = `${Math.round(((indicePassoAtual + 1) / passosTutorial.length) * 100)}%`;
        if (titEl) titEl.textContent = passo.titulo || '';
        if (resEl) resEl.textContent = passo.resumo || '';

        if (listEl) {
            listEl.replaceChildren();
            (passo.detalhes || []).forEach(function(itemTxt) {
                const li = document.createElement('li');
                li.className = 'mb-1';
                li.textContent = itemTxt;
                listEl.appendChild(li);
            });
        }

        if (btnTutAnt) btnTutAnt.disabled = (indicePassoAtual === 0);
        if (btnTutProx) {
            btnTutProx.textContent = (indicePassoAtual === passosTutorial.length - 1) ? 'Concluir' : 'Próximo';
        }
        if (btnDestacar) {
            const alvoExiste = passo.alvo_seletor && document.querySelector(passo.alvo_seletor);
            btnDestacar.style.display = alvoExiste ? 'inline-block' : 'none';
        }
    }

    function renderizarNovidades() {
        const container = document.getElementById('listaNovidadesContainer');
        if (!container) return;
        container.replaceChildren();

        listaNovidades.forEach(function(bloco, idxBloco) {
            const card = document.createElement('div');
            card.className = 'p-3 rounded-3';
            card.style.backgroundColor = 'var(--bg-subtle)';
            card.style.border = '1px solid var(--border-color)';

            const header = document.createElement('div');
            header.className = 'd-flex justify-content-between align-items-center gap-2 mb-2';

            const badge = document.createElement('span');
            badge.className = idxBloco === 0
                ? 'badge bg-primary-subtle text-primary-emphasis border border-primary-subtle'
                : 'badge bg-secondary-subtle text-secondary-emphasis border border-secondary-subtle';
            badge.style.fontSize = '0.68rem';
            badge.textContent = idxBloco === 0 ? `v${bloco.versao} • Atual` : `v${bloco.versao}`;

            const dtSpan = document.createElement('span');
            dtSpan.className = 'text-secondary-fin';
            dtSpan.style.fontSize = '0.72rem';
            dtSpan.textContent = bloco.data || '';

            header.appendChild(badge);
            header.appendChild(dtSpan);

            const h = document.createElement('div');
            h.className = 'fw-bold small mb-2';
            h.textContent = bloco.titulo || '';

            const ul = document.createElement('ul');
            ul.className = 'small mb-0 ps-3';
            ul.style.lineHeight = '1.5';

            (bloco.itens || []).forEach(function(nov) {
                const li = document.createElement('li');
                li.className = 'mb-1';
                const strong = document.createElement('strong');
                strong.textContent = (nov.rotulo || '') + ': ';
                li.appendChild(strong);
                li.appendChild(document.createTextNode(nov.descricao || ''));
                ul.appendChild(li);
            });

            card.appendChild(header);
            card.appendChild(h);
            card.appendChild(ul);
            container.appendChild(card);
        });
    }

    if (modalAjudaEl) {
        renderizarPassoTutorial(0);
        renderizarNovidades();

        if (tabBtnGuia) tabBtnGuia.addEventListener('click', function() { alternarAbaAjuda('guia'); });
        if (tabBtnNovidades) tabBtnNovidades.addEventListener('click', function() { alternarAbaAjuda('novidades'); });

        if (btnTutAnt) {
            btnTutAnt.addEventListener('click', function() { renderizarPassoTutorial(indicePassoAtual - 1); });
        }
        if (btnTutProx) {
            btnTutProx.addEventListener('click', function() {
                if (indicePassoAtual < passosTutorial.length - 1) {
                    renderizarPassoTutorial(indicePassoAtual + 1);
                } else {
                    marcarTudoComoVisto();
                    const inst = bootstrap.Modal.getInstance(modalAjudaEl);
                    if (inst) inst.hide();
                }
            });
        }
        if (btnTutPular) {
            btnTutPular.addEventListener('click', function() {
                marcarTudoComoVisto();
                const inst = bootstrap.Modal.getInstance(modalAjudaEl);
                if (inst) inst.hide();
            });
        }
        if (btnDestacar) {
            btnDestacar.addEventListener('click', function() {
                const passo = passosTutorial[indicePassoAtual];
                const alvo = passo && passo.alvo_seletor ? document.querySelector(passo.alvo_seletor) : null;
                const inst = bootstrap.Modal.getInstance(modalAjudaEl);
                if (inst) inst.hide();
                if (alvo) {
                    alvo.scrollIntoView({ behavior: 'smooth', block: 'center' });
                    alvo.classList.add('tutorial-highlight');
                    setTimeout(function() { alvo.classList.remove('tutorial-highlight'); }, 2400);
                }
            });
        }
        if (btnNovVerGuia) {
            btnNovVerGuia.addEventListener('click', function() {
                renderizarPassoTutorial(0);
                alternarAbaAjuda('guia');
            });
        }
        if (btnNovEntendi) {
            btnNovEntendi.addEventListener('click', marcarTudoComoVisto);
        }
        modalAjudaEl.addEventListener('hidden.bs.modal', marcarTudoComoVisto);

        if (btnAbrirAjuda) {
            btnAbrirAjuda.addEventListener('click', function() {
                renderizarPassoTutorial(0);
                alternarAbaAjuda('guia');
                new bootstrap.Modal(modalAjudaEl).show();
            });
        }

        // Exibição automática no primeiro acesso ou em nova versão
        const jaViuTutorial = localStorage.getItem(KEY_TUTORIAL_VISTO) === 'true';
        const versaoVista = localStorage.getItem(KEY_VERSAO_VISTA);

        if (!jaViuTutorial) {
            if (dotNovidade) dotNovidade.style.display = 'block';
            alternarAbaAjuda('guia');
            setTimeout(function() {
                new bootstrap.Modal(modalAjudaEl).show();
            }, 350);
        } else if (versaoVista !== versaoAtualApp) {
            if (dotNovidade) dotNovidade.style.display = 'block';
            alternarAbaAjuda('novidades');
            setTimeout(function() {
                new bootstrap.Modal(modalAjudaEl).show();
            }, 350);
        }
    }

    if (selectDividaModalTransacao) {
        selectDividaModalTransacao.addEventListener('change', function() {
            const opt = this.options[this.selectedIndex];
            const v = opt.getAttribute('data-valor');
            const d = opt.getAttribute('data-desc');
            if (v && valorTotalInput) valorTotalInput.value = parseFloat(v.replace(',', '.')).toFixed(2).replace('.', ',');
            if (d && inputDescNova) inputDescNova.value = d;
        });
    }

    // Botão rápido "Pagar" na linha do lançamento
    document.querySelectorAll('.btn-pagar-item-rapido').forEach(function(btn) {
        btn.addEventListener('click', function(e) {
            e.stopPropagation();
            const divId = this.getAttribute('data-divida-id');
            const saldo = this.getAttribute('data-divida-saldo');
            const dono = this.getAttribute('data-divida-dono');
            const cartao = this.getAttribute('data-divida-cartao');
            const desc = this.getAttribute('data-divida-desc');

            const selDivida = document.getElementById('selectDividaPessoal');
            const inpVal = document.getElementById('inputValorPagarDivida');
            const selDono = document.getElementById('selectDonoPagarDivida');
            const selCartao = document.getElementById('selectCartaoPagarDivida');
            const inpDesc = document.getElementById('inputDescPagarDivida');

            if (selDivida) selDivida.value = divId;
            if (inpVal && saldo) inpVal.value = parseFloat(saldo.replace(',', '.')).toFixed(2).replace('.', ',');
            if (selDono && dono) selDono.value = dono;
            if (selCartao) selCartao.value = cartao || '';
            if (inpDesc && desc) inpDesc.value = 'Pagamento: ' + desc;

            const modalEl = document.getElementById('modalPagarDividaPessoal');
            if (modalEl) new bootstrap.Modal(modalEl).show();
        });
    });


    // Exclusão inteligente de compras parceladas (apenas esta / futuras / todas)
    const modalExcluirEl = document.getElementById('modalExcluirParcelada');
    const formExcluirParcelada = document.getElementById('formExcluirParcelada');
    const excluirTituloEl = document.getElementById('excluirParceladaTitulo');
    const labelExclFuturas = document.getElementById('labelExclFuturas');
    const labelExclTodas = document.getElementById('labelExclTodas');

    document.querySelectorAll('.btn-excluir-parcelada').forEach(function(btn) {
        btn.addEventListener('click', function(e) {
            e.stopPropagation();
            const url = this.getAttribute('data-excluir-url');
            const desc = this.getAttribute('data-desc') || 'Este lançamento';
            const total = parseInt(this.getAttribute('data-total') || '1', 10);
            const futuras = parseInt(this.getAttribute('data-futuras') || '1', 10);
            const origemModalId = this.getAttribute('data-origem-modal');

            if (origemModalId) {
                const origemEl = document.getElementById(origemModalId);
                const instOrigem = origemEl ? bootstrap.Modal.getInstance(origemEl) : null;
                if (instOrigem) instOrigem.hide();
            }

            if (formExcluirParcelada && url) formExcluirParcelada.action = url;
            if (excluirTituloEl) excluirTituloEl.textContent = desc;
            if (labelExclFuturas) {
                labelExclFuturas.textContent = `Esta e as próximas parcelas (${futuras} no total)`;
            }
            if (labelExclTodas) {
                labelExclTodas.textContent = `Todas as parcelas da compra (${total} no total)`;
            }
            const radioUnica = document.getElementById('escExclUnica');
            if (radioUnica) radioUnica.checked = true;

            if (modalExcluirEl) new bootstrap.Modal(modalExcluirEl).show();
        });
    });

    // Simulação e antecipação de parcelas
    const mapParcelamentos = lerJsonScript('parcelamentos-meta-data', {});
    const modalAnteciparEl = document.getElementById('modalAnteciparParcelas');
    const formAntecipar = document.getElementById('formAnteciparParcelas');
    const inputQtdAnt = document.getElementById('inputQtdAntecipar');
    const inputDescAnt = document.getElementById('inputDescontoAntecipar');
    const selectOrdemAnt = document.getElementById('selectOrdemAntecipar');
    const btnConfAnt = document.getElementById('btnConfirmarAntecipacao');
    let parcelamentoAtivo = null;

    function formatarBRL(num) {
        return 'R$ ' + Number(num || 0).toFixed(2).replace('.', ',');
    }

    function atualizarResumoAntecipacao() {
        if (!parcelamentoAtivo || !inputQtdAnt || !selectOrdemAnt) return;
        const futuras = parcelamentoAtivo.futuras || [];
        const maxQtd = futuras.length;
        let qtd = parseInt(inputQtdAnt.value, 10);
        if (isNaN(qtd) || qtd < 1) qtd = 1;
        if (qtd > maxQtd) qtd = maxQtd;

        const ordem = selectOrdemAnt.value === 'proximas' ? 'proximas' : 'ultimas';
        const escolhidas = ordem === 'ultimas' ? futuras.slice(maxQtd - qtd) : futuras.slice(0, qtd);
        const bruto = escolhidas.reduce((acc, item) => acc + Number(item.valor || 0), 0);

        const descRaw = (inputDescAnt ? inputDescAnt.value : '').replace('R$', '').replace(/\s+/g, '').replace(',', '.');
        const desconto = Math.max(0, parseFloat(descRaw) || 0);
        const erroEl = document.getElementById('anteciparErroDesconto');
        const listaEl = document.getElementById('anteciparListaSelecionadas');
        const brutoEl = document.getElementById('anteciparValorBruto');
        const descEl = document.getElementById('anteciparValorDesconto');
        const liqEl = document.getElementById('anteciparValorLiquido');

        if (listaEl) {
            const resumoItens = escolhidas.length <= 4
                ? escolhidas.map(i => `${i.rotulo} (${i.competencia})`).join(', ')
                : `${escolhidas[0].rotulo} (${escolhidas[0].competencia}) até ${escolhidas[escolhidas.length - 1].rotulo} (${escolhidas[escolhidas.length - 1].competencia})`;
            listaEl.textContent = resumoItens;
        }
        if (brutoEl) brutoEl.textContent = formatarBRL(bruto);
        if (descEl) descEl.textContent = '- ' + formatarBRL(desconto);

        if (desconto >= bruto) {
            if (liqEl) liqEl.textContent = formatarBRL(0);
            if (erroEl) {
                erroEl.style.display = 'block';
                erroEl.textContent = 'O desconto deve ser menor que o valor total das parcelas selecionadas.';
            }
            if (btnConfAnt) btnConfAnt.disabled = true;
        } else {
            if (liqEl) liqEl.textContent = formatarBRL(bruto - desconto);
            if (erroEl) erroEl.style.display = 'none';
            if (btnConfAnt) btnConfAnt.disabled = false;
        }
    }

    document.querySelectorAll('.btn-antecipar-parcelas').forEach(function(btn) {
        btn.addEventListener('click', function(e) {
            e.stopPropagation();
            const txId = this.getAttribute('data-tx-id');
            const meta = mapParcelamentos[String(txId)];
            if (!meta) return;

            const origemModalId = this.getAttribute('data-origem-modal');
            if (origemModalId) {
                const origemEl = document.getElementById(origemModalId);
                const instOrigem = origemEl ? bootstrap.Modal.getInstance(origemEl) : null;
                if (instOrigem) instOrigem.hide();
            }

            parcelamentoAtivo = meta;
            if (formAntecipar) formAntecipar.action = meta.url;
            const nomeEl = document.getElementById('anteciparNomeCompra');
            const subEl = document.getElementById('anteciparSubtitulo');
            if (nomeEl) nomeEl.textContent = meta.nome_base;
            if (subEl) {
                const totalFut = meta.futuras.reduce((a, b) => a + Number(b.valor || 0), 0);
                subEl.textContent = `${meta.cartao} • ${meta.futuras.length} parcela(s) futura(s) (${formatarBRL(totalFut)})`;
            }

            if (inputQtdAnt) {
                inputQtdAnt.max = String(meta.futuras.length);
                inputQtdAnt.value = String(meta.futuras.length);
            }
            if (inputDescAnt) inputDescAnt.value = '';
            if (selectOrdemAnt) selectOrdemAnt.value = 'ultimas';
            if (btnConfAnt) {
                btnConfAnt.disabled = false;
                btnConfAnt.textContent = 'Confirmar antecipação';
            }

            atualizarResumoAntecipacao();
            if (modalAnteciparEl) new bootstrap.Modal(modalAnteciparEl).show();
        });
    });

    if (inputQtdAnt) inputQtdAnt.addEventListener('input', atualizarResumoAntecipacao);
    if (inputDescAnt) inputDescAnt.addEventListener('input', atualizarResumoAntecipacao);
    if (selectOrdemAnt) selectOrdemAnt.addEventListener('change', atualizarResumoAntecipacao);

    document.querySelectorAll('.form-protegido').forEach(function(form) {
        form.addEventListener('submit', function() {
            const btn = form.querySelector('button[type="submit"]');
            if (btn && !btn.disabled) {
                btn.disabled = true;
                btn.textContent = 'Salvando...';
            }
        });
    });

    // Modo privacidade (ocultar valores)
    const btnPrivacy = document.getElementById('btnPrivacyMode');
    const iconPrivacy = document.getElementById('iconPrivacy');
    function aplicarEstadoPrivacidade(ativo) {
        document.body.classList.toggle('privacy-blur', ativo);
        if (iconPrivacy) {
            iconPrivacy.className = ativo ? 'bi bi-eye-slash' : 'bi bi-eye';
        }
    }
    aplicarEstadoPrivacidade(localStorage.getItem('finpro_privacy_blur') === 'true');
    if (btnPrivacy) {
        btnPrivacy.addEventListener('click', function() {
            const novoEstado = !document.body.classList.contains('privacy-blur');
            localStorage.setItem('finpro_privacy_blur', novoEstado);
            aplicarEstadoPrivacidade(novoEstado);
        });
    }

    // Gráficos Chart.js adaptativos ao tema
    let chartCategorias = null;
    let chartEvolucao = null;

    function obterCoresGrafico() {
        const dark = document.documentElement.getAttribute('data-bs-theme') === 'dark';
        return {
            texto: dark ? '#cbd5e1' : '#334155',
            grade: dark ? 'rgba(148, 163, 184, 0.14)' : 'rgba(15, 23, 42, 0.08)',
            barra: dark ? '#3b82f6' : '#1d4ed8'
        };
    }

    function atualizarTemaGraficos() {
        const cores = obterCoresGrafico();
        if (chartCategorias) {
            chartCategorias.options.plugins.legend.labels.color = cores.texto;
            chartCategorias.update();
        }
        if (chartEvolucao) {
            chartEvolucao.data.datasets[0].backgroundColor = cores.barra;
            chartEvolucao.options.scales.x.ticks.color = cores.texto;
            chartEvolucao.options.scales.y.ticks.color = cores.texto;
            chartEvolucao.options.scales.y.grid.color = cores.grade;
            chartEvolucao.update();
        }
    }

    // Alternância de tema claro/escuro
    const btnDark = document.getElementById('btnDarkMode');
    const iconDark = document.getElementById('iconDarkMode');
    function aplicarTemaEscuro(ativo) {
        document.documentElement.setAttribute('data-bs-theme', ativo ? 'dark' : 'light');
        if (iconDark) {
            iconDark.className = ativo ? 'bi bi-sun' : 'bi bi-moon';
        }
        atualizarTemaGraficos();
    }
    aplicarTemaEscuro(localStorage.getItem('finpro_dark_mode') === 'true');
    if (btnDark) {
        btnDark.addEventListener('click', function() {
            const novoEstado = document.documentElement.getAttribute('data-bs-theme') !== 'dark';
            localStorage.setItem('finpro_dark_mode', novoEstado);
            aplicarTemaEscuro(novoEstado);
        });
    }

    // Busca e filtros rápidos
    const inputBusca = document.getElementById('inputBuscaTransacao');
    let filtroChipAtivo = 'todos';

    function aplicarFiltrosLista() {
        const termo = (inputBusca ? inputBusca.value : '').toLowerCase().trim();
        document.querySelectorAll('.item-transacao-lista').forEach(function(item) {
            const texto = item.innerText.toLowerCase();
            const bateTexto = !termo || texto.includes(termo);
            let bateChip = true;

            if (filtroChipAtivo === 'titular') bateChip = item.dataset.titular === '1';
            else if (filtroChipAtivo === 'terceiros') bateChip = item.dataset.titular === '0';
            else if (filtroChipAtivo === 'fixos') bateChip = item.dataset.fixo === '1';
            else if (filtroChipAtivo === 'cartao') bateChip = item.dataset.cartao === '1';
            else if (filtroChipAtivo === 'pix') bateChip = item.dataset.cartao === '0';

            item.style.display = (bateTexto && bateChip) ? 'flex' : 'none';
        });
    }

    if (inputBusca) inputBusca.addEventListener('input', aplicarFiltrosLista);
    document.querySelectorAll('.chip-filtro').forEach(function(chip) {
        chip.addEventListener('click', function() {
            document.querySelectorAll('.chip-filtro').forEach(c => c.classList.remove('active'));
            this.classList.add('active');
            filtroChipAtivo = this.dataset.filtro;
            aplicarFiltrosLista();
        });
    });

    // Simulador de impacto no orçamento
    const btnSimular = document.getElementById('btnAnalisarCompra');
    if (btnSimular) {
        btnSimular.addEventListener('click', function() {
            const valTotal = parseFloat(document.getElementById('simValorTotal').value) || 0;
            const parc = Math.max(1, parseInt(document.getElementById('simParcelas').value) || 1);
            const boxRes = document.getElementById('resultadoSimulador');
            const saldoRestanteAtual = Number(dashboardConfig.saldo_restante) || 0;
            const valorMeta = Number(dashboardConfig.valor_meta) || 0;

            boxRes.style.display = 'block';
            if (valTotal <= 0) {
                boxRes.className = 'p-3 rounded-2 small alert alert-secondary mb-0';
                boxRes.textContent = 'Informe um valor válido.';
                return;
            }

            const valorParcela = valTotal / parc;
            const novoSaldo = saldoRestanteAtual - valorParcela;

            if (valorMeta <= 0) {
                boxRes.className = 'p-3 rounded-2 small alert alert-secondary mb-0';
                boxRes.textContent = `Parcela de R$ ${valorParcela.toFixed(2)}/mês. Defina uma meta mensal para calcular a margem.`;
            } else if (novoSaldo >= valorMeta * 0.15) {
                boxRes.className = 'p-3 rounded-2 small alert alert-success mb-0';
                boxRes.textContent = `Viável: a parcela de R$ ${valorParcela.toFixed(2)} mantém R$ ${novoSaldo.toFixed(2)} livres na meta.`;
            } else if (novoSaldo >= 0) {
                boxRes.className = 'p-3 rounded-2 small alert alert-warning mb-0';
                boxRes.textContent = `Atenção: a parcela de R$ ${valorParcela.toFixed(2)} deixará R$ ${novoSaldo.toFixed(2)} disponíveis na meta.`;
            } else {
                boxRes.className = 'p-3 rounded-2 small alert alert-danger mb-0';
                boxRes.textContent = `Acima da meta: a parcela de R$ ${valorParcela.toFixed(2)} excede o limite em R$ ${Math.abs(novoSaldo).toFixed(2)}.`;
            }
        });
    }

    // Consentimento LGPD
    const lgpdBanner = document.getElementById("lgpd-banner");
    const btnAceitarCookies = document.getElementById("btn-aceitar-cookies");
    const btnApenasEssenciais = document.getElementById("btn-apenas-essenciais");
    const statusConsentimento = localStorage.getItem("lgpd_consentido");
    if (!statusConsentimento && lgpdBanner) {
        lgpdBanner.style.display = "block";
    } else if (statusConsentimento === "todos") {
        carregarAnalyticsConsentido();
    }

    if (btnAceitarCookies) {
        btnAceitarCookies.addEventListener("click", function() {
            localStorage.setItem("lgpd_consentido", "todos");
            if (lgpdBanner) lgpdBanner.style.display = "none";
            carregarAnalyticsConsentido();
        });
    }

    if (btnApenasEssenciais) {
        btnApenasEssenciais.addEventListener("click", function() {
            localStorage.setItem("lgpd_consentido", "essenciais");
            if (lgpdBanner) lgpdBanner.style.display = "none";
        });
    }

    setTimeout(function() {
        document.querySelectorAll('.alert-dismissible').forEach(function(alerta) {
            new bootstrap.Alert(alerta).close();
        });
    }, 3500);

    // Divisão de despesa com terceiros
    const toggleDivisao = document.getElementById('toggleDivisao');
    const secaoDivisaoAmigos = document.getElementById('secaoDivisaoAmigos');
    const listaCamposDivisao = document.getElementById('listaCamposDivisao');
    const btnAddPessoaExtra = document.getElementById('btnAddPessoaExtra');
    const btnDividirIgualmente = document.getElementById('btnDividirIgualmente');

    if (toggleDivisao) {
        toggleDivisao.addEventListener('change', function() {
            secaoDivisaoAmigos.style.display = this.checked ? 'block' : 'none';
        });
    }

    if (btnAddPessoaExtra) {
        btnAddPessoaExtra.addEventListener('click', function() {
            const primeiraLinha = listaCamposDivisao.querySelector('.linha-divisao');
            const novaLinha = primeiraLinha.cloneNode(true);
            novaLinha.querySelector('select').value = '';
            novaLinha.querySelector('input').value = '';
            listaCamposDivisao.appendChild(novaLinha);
        });
    }

    document.addEventListener('click', function(e) {
        if (e.target.closest('.btn-remover-linha')) {
            const linhas = listaCamposDivisao.querySelectorAll('.linha-divisao');
            if (linhas.length > 1) {
                e.target.closest('.linha-divisao').remove();
            } else {
                linhas[0].querySelector('select').value = '';
                linhas[0].querySelector('input').value = '';
            }
        }
    });

    if (btnDividirIgualmente) {
        btnDividirIgualmente.addEventListener('click', function() {
            const valorTotal = parseFloat(valorTotalInput.value.replace(',', '.')) || 0;
            const linhas = listaCamposDivisao.querySelectorAll('.linha-divisao');
            const qtdPessoas = linhas.length + 1;
            if (valorTotal > 0 && qtdPessoas > 1) {
                const valorPorPessoa = (valorTotal / qtdPessoas).toFixed(2).replace('.', ',');
                linhas.forEach(linha => {
                    linha.querySelector('.input-valor-extra').value = valorPorPessoa;
                });
            }
        });
    }

    // Renderização dos gráficos
    const coresIniciais = obterCoresGrafico();
    const ctxCat = document.getElementById('graficoGastos');
    const labelsCat = lerJsonScript('labels-data', []);
    const dadosCat = lerJsonScript('valores-data', []);

    if (ctxCat && labelsCat.length > 0) {
        chartCategorias = new Chart(ctxCat, {
            type: 'doughnut',
            data: {
                labels: labelsCat,
                datasets: [{
                    data: dadosCat,
                    backgroundColor: ['#2563eb', '#0d9488', '#475569', '#0284c7', '#64748b', '#d97706', '#dc2626', '#7c3aed'],
                    borderWidth: 0
                }]
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                plugins: {
                    legend: {
                        position: 'bottom',
                        labels: {
                            color: coresIniciais.texto,
                            usePointStyle: true,
                            boxWidth: 8,
                            padding: 12,
                            font: { family: "'Inter', sans-serif", size: 11 }
                        }
                    }
                },
                cutout: '68%'
            }
        });
    } else if (ctxCat) {
        const avisoVazio = document.createElement('div');
        avisoVazio.className = 'd-flex align-items-center justify-content-center h-100 rounded-2';
        avisoVazio.style.backgroundColor = 'var(--bg-subtle)';
        const pVazio = document.createElement('p');
        pVazio.className = 'text-secondary-fin small mb-0';
        pVazio.textContent = 'Sem lançamentos pessoais neste período.';
        avisoVazio.appendChild(pVazio);
        ctxCat.replaceWith(avisoVazio);
    }

    const ctxEvo = document.getElementById('graficoEvolucao');
    const labelsEvo = lerJsonScript('labels-evolucao-data', []);
    const dadosEvo = lerJsonScript('valores-evolucao-data', []);
    if (ctxEvo && labelsEvo.length > 0) {
        chartEvolucao = new Chart(ctxEvo, {
            type: 'bar',
            data: {
                labels: labelsEvo,
                datasets: [{
                    label: 'Gastos (R$)',
                    data: dadosEvo,
                    backgroundColor: coresIniciais.barra,
                    borderRadius: 6
                }]
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                plugins: { legend: { display: false } },
                scales: {
                    x: {
                        grid: { display: false },
                        ticks: { color: coresIniciais.texto }
                    },
                    y: {
                        beginAtZero: true,
                        grid: { color: coresIniciais.grade },
                        ticks: { color: coresIniciais.texto }
                    }
                }
            }
        });
    }

    const btnVerCat = document.getElementById('btnVerCategorias');
    const btnVerEvo = document.getElementById('btnVerEvolucao');
    const boxCat = document.getElementById('containerGraficoCategorias');
    const boxEvo = document.getElementById('containerGraficoEvolucao');

    if (btnVerCat && btnVerEvo) {
        btnVerCat.addEventListener('click', function() {
            btnVerCat.classList.add('active');
            btnVerEvo.classList.remove('active');
            boxCat.style.display = 'block';
            boxEvo.style.display = 'none';
        });
        btnVerEvo.addEventListener('click', function() {
            btnVerEvo.classList.add('active');
            btnVerCat.classList.remove('active');
            boxEvo.style.display = 'block';
            boxCat.style.display = 'none';
        });
    }
}

if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', inicializarDashboard);
} else {
    inicializarDashboard();
}

function atualizarValorPagamento(select, inputId) {
    var valor = select.options[select.selectedIndex].getAttribute('data-valor');
    if (valor) {
        var valorFormatado = parseFloat(valor.replace(',', '.')).toFixed(2).replace('.', ',');
        document.getElementById(inputId).value = valorFormatado;
    }
}

if ('serviceWorker' in navigator) {
    navigator.serviceWorker.register('/sw.js').catch(function() {});
}

let promptInstalacao;
const btnInstalar = document.getElementById('btnInstalarApp');
window.addEventListener('beforeinstallprompt', (e) => {
    e.preventDefault();
    promptInstalacao = e;
    if (btnInstalar) btnInstalar.style.display = 'inline-flex';
});

if (btnInstalar) {
    btnInstalar.addEventListener('click', async () => {
        if (promptInstalacao) {
            promptInstalacao.prompt();
            const { outcome } = await promptInstalacao.userChoice;
            if (outcome === 'accepted') btnInstalar.style.display = 'none';
            promptInstalacao = null;
        }
    });
}

window.addEventListener('pageshow', function (event) {
    if (event.persisted) {
        document.body.style.visibility = 'hidden';
        window.location.reload();
    }
});
