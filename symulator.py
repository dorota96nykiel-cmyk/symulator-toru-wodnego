from nicegui import ui
import random


# ============================================================
# PARAMETRY STAŁE MODELU
# ============================================================

L_TORU = 50.0                  # długość toru wodnego [Mm]
V_STATKU = 10.0                # prędkość statku [Mm/h = węzły]
ODSTEP_MIN = 0.5               # minimalny odstęp statków w tym samym kierunku [Mm]

LATA_INWESTYCJI = 50
KOSZT_BUDOWY_Mm = 5_000_000    # koszt budowy mijanki [USD/Mm]

DT_REAL = 0.05                 # odświeżanie aplikacji: 20 razy/s
DT_H = 1.0 / 60.0              # stały krok modelu: 1 minuta symulacji


# ============================================================
# STAN SYMULACJI
# ============================================================

def nowy_stan():
    return {
        "kolejka_M": 0,
        "kolejka_P": 0,
        "aktywne": [],

        "czas_symulacji_h": 0.0,

        # łączny czas oczekiwania w statko-godzinach
        "czekanie_M_h": 0.0,
        "czekanie_P_h": 0.0,

        "wygenerowane_M": 0,
        "wygenerowane_P": 0,

        "obsluzone_M": 0,
        "obsluzone_P": 0,

        # akumulator czasu do płynnej animacji
        "akumulator_min": 0.0,
    }


stan = nowy_stan()

params = {
    "przyspieszenie": 10,      # ile minut symulacji mija w 1 sekundę rzeczywistą
    "lambda_M": 0.2,           # MORZE -> PORT [statki/h]
    "lambda_P": 0.2,           # PORT -> MORZE [statki/h]
    "l_poszerzenia": 10.0,     # długość mijanki [Mm]
    "koszt_doba": 30000.0,     # koszt postoju statku [USD/dzień]
}


# ============================================================
# FUNKCJE POMOCNICZE
# ============================================================

def reset_symulacji():
    global stan
    stan = nowy_stan()
    akt_ui()


def granice_mijanki(l_poszerzenia):
    """
    Mijanka znajduje się na środku toru.
    """
    m_start = L_TORU / 2.0 - l_poszerzenia / 2.0
    m_end = L_TORU / 2.0 + l_poszerzenia / 2.0
    return m_start, m_end


def suma_czekania_h(dane_stanu):
    """
    Łączny czas oczekiwania statków w kolejce [statko-godziny].
    """
    return dane_stanu["czekanie_M_h"] + dane_stanu["czekanie_P_h"]


def koszt_budowy_roczny(l_poszerzenia):
    """
    Roczny koszt budowy/amortyzacji mijanki.

    koszt = długość mijanki * 5 mln USD/Mm / 50 lat
    """
    return (l_poszerzenia * KOSZT_BUDOWY_Mm) / LATA_INWESTYCJI


def koszt_przestojow_w_okresie(dane_stanu, koszt_doba):
    """
    Koszt przestojów w zasymulowanym okresie.
    """
    koszt_godzina = koszt_doba / 24.0
    return suma_czekania_h(dane_stanu) * koszt_godzina


def koszt_przestojow_roczny(dane_stanu, koszt_doba):
    """
    Estymowany roczny koszt przestojów.
    """
    dni_sym = dane_stanu["czas_symulacji_h"] / 24.0

    if dni_sym <= 0:
        return 0.0

    koszt_okres = koszt_przestojow_w_okresie(dane_stanu, koszt_doba)
    koszt_roczny = koszt_okres * (365.0 / dni_sym)

    return koszt_roczny


def funkcja_celu(dane_stanu, l_poszerzenia, koszt_doba):
    """
    Funkcja celu:
    roczny koszt przestojów + roczny koszt budowy mijanki.
    """
    return koszt_przestojow_roczny(dane_stanu, koszt_doba) + koszt_budowy_roczny(l_poszerzenia)


def usd(x):
    """
    Formatowanie wartości pieniężnych.
    """
    return f"${x:,.0f}".replace(",", " ")


def pojemnosc_mijanki_ok(dane_stanu, l_poszerzenia):
    """
    Pojemność mijanki: 1 statek na 1 Mm.
    Dla mijanki 10 Mm maksymalnie 10 statków może znajdować się w obszarze mijanki.
    """
    if l_poszerzenia <= 0:
        return True
    m_start, m_end = granice_mijanki(l_poszerzenia)

    liczba_w_mijance = 0

    for s in dane_stanu["aktywne"]:
        if m_start <= s["x"] <= m_end:
            liczba_w_mijance += 1

    pojemnosc = int(l_poszerzenia)

    return liczba_w_mijance < pojemnosc


# ============================================================
# WARUNKI WEJŚCIA NA TOR
# ============================================================

def moze_wejsc_M(dane_stanu, l_poszerzenia):
    """
    Statek z MORZA płynie do PORTU.
    Kierunek: dir = +1.
    Start: x = 0.
    """

    # odstęp od statków w tym samym kierunku przy wejściu
    if any(s["dir"] == 1 and s["x"] < ODSTEP_MIN for s in dane_stanu["aktywne"]):
        return False

    # brak mijanki: tor musi być wolny od statków z przeciwka
    if l_poszerzenia <= 0:
        if any(s["dir"] == -1 for s in dane_stanu["aktywne"]):
            return False

    # z mijanką: przewidywane spotkanie z każdym statkiem z przeciwka
    # musi wypaść w obszarze mijanki
    else:
        m_start, m_end = granice_mijanki(l_poszerzenia)

        for s in dane_stanu["aktywne"]:
            if s["dir"] == -1:
                # nowy statek jest na x=0, przeciwny na x=s["x"]
                # przy jednakowych prędkościach spotkanie wypada w połowie
                x_meet = s["x"] / 2.0

                if not (m_start <= x_meet <= m_end):
                    return False

    if not pojemnosc_mijanki_ok(dane_stanu, l_poszerzenia):
        return False

    return True


def moze_wejsc_P(dane_stanu, l_poszerzenia):
    """
    Statek z PORTU płynie do MORZA.
    Kierunek: dir = -1.
    Start: x = L_TORU.
    """

    # odstęp od statków w tym samym kierunku przy wejściu z portu
    if any(s["dir"] == -1 and s["x"] > L_TORU - ODSTEP_MIN for s in dane_stanu["aktywne"]):
        return False

    # brak mijanki: tor musi być wolny od statków z przeciwka
    if l_poszerzenia <= 0:
        if any(s["dir"] == 1 for s in dane_stanu["aktywne"]):
            return False

    # z mijanką: przewidywane spotkanie z każdym statkiem z przeciwka
    # musi wypaść w obszarze mijanki
    else:
        m_start, m_end = granice_mijanki(l_poszerzenia)

        for s in dane_stanu["aktywne"]:
            if s["dir"] == 1:
                # nowy statek jest na x=L_TORU, przeciwny na x=s["x"]
                x_meet = (L_TORU + s["x"]) / 2.0

                if not (m_start <= x_meet <= m_end):
                    return False

    if not pojemnosc_mijanki_ok(dane_stanu, l_poszerzenia):
        return False

    return True


# ============================================================
# JEDEN KROK MODELU
# ============================================================

def krok_modelu(dane_stanu, dane_params, rng=random):
    """
    Jeden krok modelu = 1 minuta symulacji.

    Przyspieszenie NIE wpływa na wynik modelu.
    Przyspieszenie wpływa tylko na liczbę kroków wykonywanych na sekundę animacji.
    """

    dt_sim_h = DT_H

    # --------------------------------------------------------
    # 1. Ruch statków aktywnych
    # --------------------------------------------------------

    for s in dane_stanu["aktywne"][:]:
        s["x"] += V_STATKU * dt_sim_h * s["dir"]

        if s["x"] >= L_TORU:
            dane_stanu["aktywne"].remove(s)
            dane_stanu["obsluzone_M"] += 1

        elif s["x"] <= 0.0:
            dane_stanu["aktywne"].remove(s)
            dane_stanu["obsluzone_P"] += 1

    # --------------------------------------------------------
    # 2. Generowanie statków — proces Poissona
    # --------------------------------------------------------

    if rng.random() < dane_params["lambda_M"] * dt_sim_h:
        dane_stanu["kolejka_M"] += 1
        dane_stanu["wygenerowane_M"] += 1

    if rng.random() < dane_params["lambda_P"] * dt_sim_h:
        dane_stanu["kolejka_P"] += 1
        dane_stanu["wygenerowane_P"] += 1

    l_poszerzenia = dane_params["l_poszerzenia"]

    # --------------------------------------------------------
    # 3. Decyzja wejścia na tor
    # --------------------------------------------------------

    krok = int(dane_stanu["czas_symulacji_h"] * 60)

    if krok % 2 == 0:
        kolejnosc = ["M", "P"]
    else:
        kolejnosc = ["P", "M"]

    for kierunek in kolejnosc:
        if kierunek == "M":
            if dane_stanu["kolejka_M"] > 0 and moze_wejsc_M(dane_stanu, l_poszerzenia):
                dane_stanu["kolejka_M"] -= 1
                dane_stanu["aktywne"].append({"dir": 1, "x": 0.0})

        elif kierunek == "P":
            if dane_stanu["kolejka_P"] > 0 and moze_wejsc_P(dane_stanu, l_poszerzenia):
                dane_stanu["kolejka_P"] -= 1
                dane_stanu["aktywne"].append({"dir": -1, "x": L_TORU})

    # --------------------------------------------------------
    # 4. Naliczanie czasu oczekiwania
    # --------------------------------------------------------

    # Czas oczekiwania doliczamy po próbie wpuszczenia statków.
    # Płacą tylko te statki, które faktycznie pozostały w kolejce.
    dane_stanu["czekanie_M_h"] += dane_stanu["kolejka_M"] * dt_sim_h
    dane_stanu["czekanie_P_h"] += dane_stanu["kolejka_P"] * dt_sim_h

    # --------------------------------------------------------
    # 5. Aktualizacja czasu
    # --------------------------------------------------------

    dane_stanu["czas_symulacji_h"] += dt_sim_h

    return dane_stanu


def fizyka_krok():
    """
    Funkcja wykonywana przez timer NiceGUI.
    """
    global stan

    if params["przyspieszenie"] <= 0:
        akt_ui()
        return

    # Do akumulatora dodajemy liczbę minut symulacji,
    # które powinny upłynąć od ostatniego odświeżenia.
    stan["akumulator_min"] += params["przyspieszenie"] * DT_REAL

    while stan["akumulator_min"] >= 1.0:
        stan = krok_modelu(stan, params)
        stan["akumulator_min"] -= 1.0

    akt_ui()


# ============================================================
# ANALIZY OFFLINE
# ============================================================

def symuluj_offline(lambda_M, lambda_P, l_poszerzenia, koszt_doba, dni=60, seed=1):
    """
    Symulacja offline do analiz.
    Nie zmienia bieżącego stanu animacji.
    """

    rng = random.Random(seed)
    lokalny_stan = nowy_stan()

    lokalne_params = {
        "przyspieszenie": 1,
        "lambda_M": lambda_M,
        "lambda_P": lambda_P,
        "l_poszerzenia": l_poszerzenia,
        "koszt_doba": koszt_doba,
    }

    liczba_krokow = int(dni * 24 * 60)

    historia_kolejki = []

    for _ in range(liczba_krokow):
        lokalny_stan = krok_modelu(lokalny_stan, lokalne_params, rng)
        historia_kolejki.append(lokalny_stan["kolejka_M"] + lokalny_stan["kolejka_P"])

    koszt_przestoju = koszt_przestojow_roczny(lokalny_stan, koszt_doba)
    koszt_budowy = koszt_budowy_roczny(l_poszerzenia)
    cel = koszt_przestoju + koszt_budowy

    return {
        "stan": lokalny_stan,
        "historia_kolejki": historia_kolejki,
        "koszt_przestoju": koszt_przestoju,
        "koszt_budowy": koszt_budowy,
        "funkcja_celu": cel,
        "czas_czekania": suma_czekania_h(lokalny_stan),
    }


def sredni_wynik_dla_wariantu(lambda_M, lambda_P, l_poszerzenia, koszt_doba, dni=60, powtorzenia=5):
    """
    Średni wynik z kilku powtórzeń, żeby ograniczyć wpływ losowości.
    """

    wyniki = []

    for seed in range(1, powtorzenia + 1):
        wynik = symuluj_offline(
            lambda_M=lambda_M,
            lambda_P=lambda_P,
            l_poszerzenia=l_poszerzenia,
            koszt_doba=koszt_doba,
            dni=dni,
            seed=seed,
        )
        wyniki.append(wynik)

    koszt_przestoju = sum(w["koszt_przestoju"] for w in wyniki) / len(wyniki)
    koszt_budowy = sum(w["koszt_budowy"] for w in wyniki) / len(wyniki)
    funkcja = sum(w["funkcja_celu"] for w in wyniki) / len(wyniki)
    czas_czekania = sum(w["czas_czekania"] for w in wyniki) / len(wyniki)

    kolejka_koncowa = sum(
        w["stan"]["kolejka_M"] + w["stan"]["kolejka_P"]
        for w in wyniki
    ) / len(wyniki)

    wygenerowane = sum(
        w["stan"]["wygenerowane_M"] + w["stan"]["wygenerowane_P"]
        for w in wyniki
    ) / len(wyniki)

    obsluzone = sum(
        w["stan"]["obsluzone_M"] + w["stan"]["obsluzone_P"]
        for w in wyniki
    ) / len(wyniki)

    return {
        "koszt_przestoju": koszt_przestoju,
        "koszt_budowy": koszt_budowy,
        "funkcja_celu": funkcja,
        "czas_czekania": czas_czekania,
        "kolejka_koncowa": kolejka_koncowa,
        "wygenerowane": wygenerowane,
        "obsluzone": obsluzone,
    }


def policz_optymalizacje():
    """
    Porównanie wariantów długości mijanki.
    """

    warianty = [0, 10, 20, 25, 30]
    wyniki = []

    wynik_bazowy = sredni_wynik_dla_wariantu(
        lambda_M=params["lambda_M"],
        lambda_P=params["lambda_P"],
        l_poszerzenia=0.0,
        koszt_doba=params["koszt_doba"],
        dni=60,
        powtorzenia=5,
    )

    koszt_bazowy = wynik_bazowy["funkcja_celu"]

    for L in warianty:
        wynik = sredni_wynik_dla_wariantu(
            lambda_M=params["lambda_M"],
            lambda_P=params["lambda_P"],
            l_poszerzenia=float(L),
            koszt_doba=params["koszt_doba"],
            dni=60,
            powtorzenia=5,
        )

        oszczednosc = koszt_bazowy - wynik["funkcja_celu"] if L > 0 else 0.0

        wyniki.append({
            "L": L,
            **wynik,
            "oszczednosc": oszczednosc,
        })

    najlepszy = min(wyniki, key=lambda x: x["funkcja_celu"])

    wiersze_html = ""

    for w in wyniki:
        czy_najlepszy = w["L"] == najlepszy["L"]

        styl_wiersza = (
            "background-color:#f0fdf4; font-weight:700; border-left:4px solid #22c55e;"
            if czy_najlepszy
            else "border-bottom:1px solid #e2e8f0;"
        )

        etykieta = "Brak mijanki" if w["L"] == 0 else f"{w['L']} Mm"
        oszczednosc_txt = "-" if w["L"] == 0 else usd(w["oszczednosc"])
        kolor_oszczednosci = "#16a34a" if w["oszczednosc"] > 0 else "#64748b"

        wiersze_html += f"""
        <tr style="{styl_wiersza}">
            <td style="padding:12px 14px; color:#1e293b;">{etykieta}</td>
            <td style="padding:12px 14px; color:#ef4444; text-align:right;">{usd(w["koszt_przestoju"])}</td>
            <td style="padding:12px 14px; color:#0284c7; text-align:right;">{usd(w["koszt_budowy"])}</td>
            <td style="padding:12px 14px; color:#0f172a; text-align:right; font-weight:800;">{usd(w["funkcja_celu"])}</td>
            <td style="padding:12px 14px; color:#475569; text-align:right;">{w["czas_czekania"]:.1f}</td>
            <td style="padding:12px 14px; color:#475569; text-align:right;">{w["kolejka_koncowa"]:.1f}</td>
            <td style="padding:12px 14px; color:{kolor_oszczednosci}; text-align:right; font-weight:700;">{oszczednosc_txt}</td>
        </tr>
        """

    html = f"""
    <div style="background:#ffffff; border:1px solid #dbeafe; border-radius:14px; padding:20px; font-family:Segoe UI, Arial, sans-serif;">

        <div style="display:flex; justify-content:space-between; align-items:flex-start; gap:20px; margin-bottom:18px;">
            <div>
                <div style="font-size:12px; color:#0284c7; font-weight:800; text-transform:uppercase;">
                    Decyzja inwestycyjna
                </div>
                <div style="font-size:24px; font-weight:900; color:#0f172a;">
                    Porównanie wariantów długości mijanki
                </div>
                <div style="font-size:13px; color:#64748b; margin-top:6px; line-height:1.45;">
                    Analiza porównuje roczne koszty systemu dla różnych długości mijanki.
                    Wyniki są średnią z 5 powtórzeń symulacji po 60 dni.
                </div>
            </div>

            <div style="background:#ecfdf5; border:1px solid #bbf7d0; border-left:5px solid #22c55e; border-radius:14px; padding:14px 18px; min-width:230px;">
                <div style="font-size:12px; color:#166534; font-weight:800; text-transform:uppercase;">
                    Rekomendacja
                </div>
                <div style="font-size:28px; color:#15803d; font-weight:900;">
                    {najlepszy["L"]} Mm
                </div>
                <div style="font-size:12px; color:#166534;">
                    najniższa funkcja celu
                </div>
            </div>
        </div>

        <div style="background:#f8fafc; border:1px solid #e2e8f0; border-radius:12px; padding:14px; margin-bottom:18px; font-size:13px; color:#334155; line-height:1.55;">
            <b>Funkcja celu:</b>
            <span style="font-family:monospace; background:white; padding:4px 8px; border-radius:8px; border:1px solid #e2e8f0;">
                C = roczny koszt przestojów + roczny koszt budowy mijanki
            </span>
            <br>
            Roczny koszt budowy:
            <span style="font-family:monospace; background:white; padding:4px 8px; border-radius:8px; border:1px solid #e2e8f0;">
                długość mijanki × 5 000 000 USD/Mm / 50 lat
            </span>
        </div>

        <div style="display:grid; grid-template-columns:repeat(4, 1fr); gap:12px; margin-bottom:18px;">
            <div style="background:white; border:1px solid #e2e8f0; border-left:5px solid #22c55e; border-radius:14px; padding:14px;">
                <div style="font-size:12px; color:#64748b; font-weight:800;">NAJLEPSZY WARIANT</div>
                <div style="font-size:24px; font-weight:900; color:#0f172a;">{najlepszy["L"]} Mm</div>
                <div style="font-size:12px; color:#64748b;">najmniejsza suma kosztów</div>
            </div>

            <div style="background:white; border:1px solid #e2e8f0; border-left:5px solid #f97316; border-radius:14px; padding:14px;">
                <div style="font-size:12px; color:#64748b; font-weight:800;">FUNKCJA CELU</div>
                <div style="font-size:24px; font-weight:900; color:#0f172a;">{usd(najlepszy["funkcja_celu"])}</div>
                <div style="font-size:12px; color:#64748b;">USD/rok</div>
            </div>

            <div style="background:white; border:1px solid #e2e8f0; border-left:5px solid #ef4444; border-radius:14px; padding:14px;">
                <div style="font-size:12px; color:#64748b; font-weight:800;">KOSZT PRZESTOJÓW</div>
                <div style="font-size:24px; font-weight:900; color:#ef4444;">{usd(najlepszy["koszt_przestoju"])}</div>
                <div style="font-size:12px; color:#64748b;">USD/rok</div>
            </div>

            <div style="background:white; border:1px solid #e2e8f0; border-left:5px solid #0284c7; border-radius:14px; padding:14px;">
                <div style="font-size:12px; color:#64748b; font-weight:800;">KOSZT BUDOWY</div>
                <div style="font-size:24px; font-weight:900; color:#0284c7;">{usd(najlepszy["koszt_budowy"])}</div>
                <div style="font-size:12px; color:#64748b;">USD/rok</div>
            </div>
        </div>

        <table style="width:100%; border-collapse:collapse; text-align:left; font-size:13px;">
            <thead>
                <tr style="background-color:#f1f5f9; border-bottom:2px solid #cbd5e1; color:#475569;">
                    <th style="padding:12px 14px;">Długość mijanki</th>
                    <th style="padding:12px 14px; text-align:right;">OPEX: przestoje</th>
                    <th style="padding:12px 14px; text-align:right;">CAPEX: budowa</th>
                    <th style="padding:12px 14px; text-align:right;">Funkcja celu</th>
                    <th style="padding:12px 14px; text-align:right;">Czas czekania [h]</th>
                    <th style="padding:12px 14px; text-align:right;">Kolejka końcowa</th>
                    <th style="padding:12px 14px; text-align:right;">Oszczędność netto</th>
                </tr>
            </thead>
            <tbody>
                {wiersze_html}
            </tbody>
        </table>

        <div style="margin-top:16px; padding:14px; background-color:#f8fafc; border-radius:12px; color:#334155; font-size:13px; line-height:1.5;">
            <b>Interpretacja:</b>
            Najlepszy wariant to ten, dla którego suma kosztów przestojów i rocznej części kosztów budowy jest najmniejsza.
            Kolumna „oszczędność netto” pokazuje różnicę względem wariantu bez mijanki.
        </div>
    </div>
    """

    wynik_analizy.content = html


def policz_stabilnosc():
    """
    Szacowanie minimalnej intensywności, przy której kolejka zaczyna narastać.
    Sprawdzamy przypadek symetryczny: lambda_M = lambda_P.
    """

    wyniki = []
    prog = None

    for i in range(1, 21):
        lam = i * 0.1

        wynik = symuluj_offline(
            lambda_M=lam,
            lambda_P=lam,
            l_poszerzenia=params["l_poszerzenia"],
            koszt_doba=params["koszt_doba"],
            dni=60,
            seed=100 + i,
        )

        hist = wynik["historia_kolejki"]

        if len(hist) > 20:
            polowa = len(hist) // 2
            pierwsza = sum(hist[:polowa]) / len(hist[:polowa])
            druga = sum(hist[polowa:]) / len(hist[polowa:])
            trend = druga - pierwsza
        else:
            trend = 0.0

        kolejka_koncowa = hist[-1] if hist else 0

        niestabilny = trend > 4 and kolejka_koncowa > 8

        if niestabilny and prog is None:
            prog = lam

        wyniki.append({
            "lambda": lam,
            "kolejka": kolejka_koncowa,
            "trend": trend,
            "niestabilny": niestabilny,
        })

    if prog is None:
        tekst_progu = "> 2.0"
        kolor_alertu = "#16a34a"
        opis = "W badanym zakresie nie wykryto jednoznacznego narastania kolejki."
    else:
        tekst_progu = f"{prog:.1f}"
        kolor_alertu = "#ef4444"
        opis = "Powyżej tej wartości kolejka zaczyna systematycznie narastać."

    wiersze_html = ""

    for w in wyniki:
        status = "niestabilny" if w["niestabilny"] else "stabilny"
        kolor = "#ef4444" if w["niestabilny"] else "#16a34a"

        wiersze_html += f"""
        <tr style="border-bottom:1px solid #e2e8f0;">
            <td style="padding:10px 12px;">{w["lambda"]:.1f}</td>
            <td style="padding:10px 12px; text-align:right;">{w["kolejka"]}</td>
            <td style="padding:10px 12px; text-align:right;">{w["trend"]:.2f}</td>
            <td style="padding:10px 12px; text-align:center; color:{kolor}; font-weight:700;">{status}</td>
        </tr>
        """

    html = f"""
    <div style="background:#ffffff; border:1px solid #dbeafe; border-radius:14px; padding:20px; font-family:Segoe UI, Arial, sans-serif;">

        <div style="font-size:12px; color:#0284c7; font-weight:800; text-transform:uppercase;">
            Analiza przepustowości
        </div>

        <div style="font-size:24px; font-weight:900; color:#0f172a;">
            Szacowanie intensywności krytycznej
        </div>

        <div style="background:#f8fafc; border:1px solid #e2e8f0; border-radius:12px; padding:14px; margin-top:14px; margin-bottom:18px; font-size:13px; color:#334155; line-height:1.5;">
            Badany jest przypadek symetryczny:
            <b>λ MORZE = λ PORT</b>.
            Dla kolejnych wartości λ sprawdzamy, czy kolejka rośnie w czasie.
        </div>

        <div style="text-align:center; background:#f8fafc; border:1px solid #e2e8f0; border-radius:16px; padding:20px; margin-bottom:18px;">
            <div style="font-size:13px; color:#64748b;">Minimalna intensywność powodująca narastanie kolejki</div>
            <div style="font-size:48px; font-weight:900; color:{kolor_alertu}; margin:8px 0;">
                λ = {tekst_progu} statku/h
            </div>
            <div style="font-size:13px; color:#64748b;">na każdy kierunek ruchu</div>
            <div style="font-size:13px; color:#334155; margin-top:12px;">{opis}</div>
        </div>

        <table style="width:100%; border-collapse:collapse; text-align:left; font-size:13px;">
            <thead>
                <tr style="background-color:#f1f5f9; border-bottom:2px solid #cbd5e1; color:#475569;">
                    <th style="padding:10px 12px;">λ [statki/h]</th>
                    <th style="padding:10px 12px; text-align:right;">Kolejka końcowa</th>
                    <th style="padding:10px 12px; text-align:right;">Trend kolejki</th>
                    <th style="padding:10px 12px; text-align:center;">Status</th>
                </tr>
            </thead>
            <tbody>
                {wiersze_html}
            </tbody>
        </table>

        <div style="margin-top:16px; padding:14px; background-color:#f8fafc; border-radius:12px; color:#334155; font-size:13px; line-height:1.5;">
            <b>Interpretacja:</b>
            trend kolejki oznacza różnicę między średnią długością kolejki w drugiej połowie symulacji
            i średnią długością kolejki w pierwszej połowie symulacji.
            Dodatni i duży trend oznacza, że system nie nadąża z obsługą statków.
        </div>
    </div>
    """

    wynik_analizy.content = html


# ============================================================
# WIZUALIZACJA SVG
# ============================================================

def rysuj_svg():
    m_start, m_end = granice_mijanki(params["l_poszerzenia"])

    svg = f"""
    <svg viewBox="0 0 700 150" width="100%" height="100%" style="border-radius: 10px;">
        <rect x="0" y="0" width="700" height="150" fill="#f1f5f9"/>
        <rect x="0" y="50" width="700" height="42" fill="#bae6fd"/>
        <rect x="100" y="58" width="500" height="26" rx="13" fill="#0284c7"/>
    """

    if params["l_poszerzenia"] > 0:
        px_start = 100 + (m_start * (500 / L_TORU))
        px_width = params["l_poszerzenia"] * (500 / L_TORU)

        svg += f"""
        <rect x="{px_start}" y="35" width="{px_width}" height="72" rx="18"
              fill="#0ea5e9" opacity="0.88"/>
        <rect x="{px_start}" y="35" width="{px_width}" height="72" rx="18"
              fill="none" stroke="#0369a1" stroke-width="2" stroke-dasharray="5,4"/>
        <text x="350" y="27" fill="#0369a1" font-size="11" font-weight="bold" text-anchor="middle">
            POSZERZONY ODCINEK TORU — MIJANKA {params["l_poszerzenia"]:.0f} Mm
        </text>
        <rect x="{px_start}" y="58" width="{px_width}" height="26" rx="13" fill="#0284c7"/>
        """

    svg += f"""
        <line x1="100" y1="25" x2="100" y2="125" stroke="#475569" stroke-width="2" stroke-dasharray="4,2"/>
        <line x1="600" y1="25" x2="600" y2="125" stroke="#475569" stroke-width="2" stroke-dasharray="4,2"/>
        <text x="95" y="20" fill="#334155" font-size="11" font-weight="bold" text-anchor="end">
            MORZE / A
        </text>
        <text x="605" y="20" fill="#334155" font-size="11" font-weight="bold" text-anchor="start">
            PORT / B
        </text>
    """

    # kolejka MORZE
    for i in range(min(stan["kolejka_M"], 15)):
        x = 85 - (i * 12)
        svg += f"""
        <path d="M {x-8} 67 L {x+4} 67 L {x+8} 71 L {x+4} 75 L {x-8} 75 Z"
              fill="#ef4444" opacity="0.55"/>
        """

    # kolejka PORT
    for i in range(min(stan["kolejka_P"], 15)):
        x = 615 + (i * 12)
        svg += f"""
        <path d="M {x+8} 67 L {x-4} 67 L {x-8} 71 L {x-4} 75 L {x+8} 75 Z"
              fill="#22c55e" opacity="0.55"/>
        """

    # statki na torze
    for s in stan["aktywne"]:
        x = 100 + (s["x"] * (500 / L_TORU))

        w_poszerzeniu = (
            params["l_poszerzenia"] > 0
            and m_start <= s["x"] <= m_end
        )

        if s["dir"] == 1:
            y = 86 if w_poszerzeniu else 71
            svg += f"""
            <path d="M {x-10} {y-5} L {x+6} {y-5} L {x+12} {y} L {x+6} {y+5} L {x-10} {y+5} Z"
                  fill="#ef4444" stroke="#7f1d1d" stroke-width="1"/>
            """
        else:
            y = 56 if w_poszerzeniu else 71
            svg += f"""
            <path d="M {x+10} {y-5} L {x-6} {y-5} L {x-12} {y} L {x-6} {y+5} L {x+10} {y+5} Z"
                  fill="#22c55e" stroke="#14532d" stroke-width="1"/>
            """

    svg += "</svg>"
    return svg


# ============================================================
# INTERFEJS UŻYTKOWNIKA
# ============================================================

ui.query("body").classes("bg-[#e2e8f0] font-sans")

with ui.row().classes("w-full p-4 gap-4 flex-nowrap"):

    with ui.column().classes(
        "w-[360px] bg-white p-5 rounded-lg shadow-md border border-slate-300 flex-shrink-0"
    ):
        ui.label("Symulator toru wodnego").classes(
            "text-2xl font-bold text-slate-800 mb-4"
        )

        ui.button(
            "RESET SYMULACJI",
            on_click=reset_symulacji,
            color="slate",
        ).classes("w-full mb-4")

        ui.label("PRZYSPIESZENIE CZASU").classes(
            "text-xs font-bold text-sky-700 uppercase mt-2"
        )
        ui.number(
            value=10,
            min=0,
            max=120,
            step=1,
        ).bind_value(params, "przyspieszenie").classes("w-full mb-1")

        lbl_info_czas = ui.label(
            "1 sekunda = 10 minut w symulacji"
        ).classes("text-[11px] text-slate-500 italic mb-2")

        ui.label("Ruch MORZE → PORT [statki/h]").classes(
            "text-xs font-bold text-red-600 uppercase mt-2"
        )
        ui.number(
            value=0.2,
            min=0.0,
            max=2.0,
            step=0.1,
            format="%.1f",
        ).bind_value(params, "lambda_M").classes("w-full mb-2")

        ui.label("Ruch PORT → MORZE [statki/h]").classes(
            "text-xs font-bold text-green-600 uppercase mt-2"
        )
        ui.number(
            value=0.2,
            min=0.0,
            max=2.0,
            step=0.1,
            format="%.1f",
        ).bind_value(params, "lambda_P").classes("w-full mb-2")

        ui.label("Długość mijanki [Mm]").classes(
            "text-xs font-bold text-sky-600 uppercase mt-2"
        )
        ui.number(
            value=10.0,
            min=0.0,
            max=30.0,
            step=5.0,
            format="%.1f",
        ).bind_value(params, "l_poszerzenia").classes("w-full mb-2")

        ui.label("Koszt przestoju [USD/doba]").classes(
            "text-xs font-bold text-orange-500 uppercase mt-2"
        )
        ui.number(
            value=30000,
            min=30000,
            max=500000,
            step=10000,
        ).bind_value(params, "koszt_doba").classes("w-full mb-2")

        ui.separator().classes("my-4")

        ui.label("Analizy systemowe").classes(
            "text-sm font-bold text-slate-700 mb-2"
        )

        ui.button(
            "POLICZ OPTYMALIZACJĘ MIJANKI",
            on_click=policz_optymalizacje,
            color="blue",
        ).classes("w-full mb-2")

        ui.button(
            "OSZACUJ INTENSYWNOŚĆ KRYTYCZNĄ",
            on_click=policz_stabilnosc,
            color="orange",
        ).classes("w-full mb-2")

        ui.label(
            "Optymalizacja porównuje warianty: 0, 10, 20, 25 i 30 Mm."
        ).classes("text-[11px] text-slate-500 italic")

    with ui.column().classes("flex-grow min-w-[650px]"):

        with ui.card().classes("w-full bg-white shadow-md p-4 border border-slate-300"):
            kontener_svg = ui.html().classes("w-full h-44")

        with ui.row().classes("w-full gap-4 mt-4"):
            with ui.card().classes("flex-1 bg-red-50 p-4 border border-red-200"):
                ui.label("MORZE → PORT").classes("font-bold text-red-800")
                lbl_q_m = ui.label("Ilość oczekująca: 0").classes(
                    "text-lg font-bold text-red-600"
                )
                lbl_t_m = ui.label("Całk. czas: 0.0 h").classes(
                    "text-sm text-slate-700"
                )
                lbl_gen_m = ui.label("Wygenerowane: 0").classes(
                    "text-xs text-slate-500"
                )

            with ui.card().classes("flex-1 bg-green-50 p-4 border border-green-200"):
                ui.label("PORT → MORZE").classes("font-bold text-green-800")
                lbl_q_p = ui.label("Ilość oczekująca: 0").classes(
                    "text-lg font-bold text-green-600"
                )
                lbl_t_p = ui.label("Całk. czas: 0.0 h").classes(
                    "text-sm text-slate-700"
                )
                lbl_gen_p = ui.label("Wygenerowane: 0").classes(
                    "text-xs text-slate-500"
                )

            with ui.card().classes(
                "flex-1 bg-sky-50 p-4 border border-sky-200 flex flex-col justify-center items-center"
            ):
                ui.label("Czas symulacji").classes("font-bold text-sky-800")
                lbl_dni = ui.label("0.0 dni").classes(
                    "text-2xl font-bold text-sky-600 font-mono"
                )
                lbl_h = ui.label("0.0 h").classes("text-xs text-slate-500")

        with ui.card().classes("w-full bg-white shadow-md p-4 mt-4"):
            ui.label("Wyniki analiz").classes(
                "text-lg font-bold text-slate-700 mb-2"
            )
            wynik_analizy = ui.html(
                """
                <div style='text-align:center; color:#64748b; padding:26px;'>
                    Rozpocznij symulację bieżącą albo wybierz analizę z menu bocznego.
                    <br>
                    Wyniki optymalizacji i stabilności pojawią się w tym miejscu.
                </div>
                """
            ).classes("w-full")


# ============================================================
# AKTUALIZACJA INTERFEJSU
# ============================================================

def akt_ui():
    if params["przyspieszenie"] == 0:
        lbl_info_czas.set_text("Symulacja wstrzymana")
    else:
        lbl_info_czas.set_text(
            f"1 sekunda rzeczywista = {params['przyspieszenie']} minut w symulacji"
        )

    kontener_svg.content = rysuj_svg()

    lbl_q_m.text = f"Ilość oczekująca: {stan['kolejka_M']}"
    lbl_q_p.text = f"Ilość oczekująca: {stan['kolejka_P']}"

    lbl_t_m.text = f"Całk. czas: {stan['czekanie_M_h']:.1f} h"
    lbl_t_p.text = f"Całk. czas: {stan['czekanie_P_h']:.1f} h"

    lbl_gen_m.text = f"Wygenerowane: {stan['wygenerowane_M']}"
    lbl_gen_p.text = f"Wygenerowane: {stan['wygenerowane_P']}"

    dni_sym = stan["czas_symulacji_h"] / 24.0
    lbl_dni.text = f"{dni_sym:.1f} dni"
    lbl_h.text = f"{stan['czas_symulacji_h']:.1f} h"


# ============================================================
# START APLIKACJI
# ============================================================

akt_ui()

ui.timer(DT_REAL, fizyka_krok)

ui.run(
    title="Symulator toru wodnego",
    port=8080,
    host="0.0.0.0",
    reload=False,
)
