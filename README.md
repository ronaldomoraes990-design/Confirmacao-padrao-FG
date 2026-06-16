# FG Viagens Corporate - Confirmação V4 Atualizada

App em Python/Streamlit para gerar confirmação de viagem em JPEG, PNG e PDF com:

- template visual FG Viagens Corporate;
- logo FG atualizado gravado como padrão;
- fonte Verdana;
- upload de PDF de bilhete aéreo;
- upload de PDF de hotel/voucher;
- extração inicial de passageiro, bilhete, localizador, cia, voo, data, origem, destino e valor;
- extração inicial de hotel, endereço, check-in, check-out, regime, localizador e valor;
- campos editáveis antes da geração;
- histórico em SQLite.

## Rodar no computador

```cmd
cd C:\Users\Usuário\Downloads\fg_confirmacao_v4_atualizado
pip install -r requirements.txt
streamlit run app.py
```

Se o comando `streamlit` não abrir:

```cmd
python -m streamlit run app.py
```

## Publicar no Streamlit Cloud

Suba para o GitHub todos estes itens:

```text
app.py
requirements.txt
README.md
historico_viagens.db
assets/logo_fg.jpeg
assets/header_plane.jpg
assets/window_plane.jpg
```

No Streamlit Cloud, selecione:

```text
Main file: app.py
```
