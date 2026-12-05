import 'package:flutter/material.dart';
import 'package:shared_preferences/shared_preferences.dart';

// ==================================================
// MODO NOCHE
// ==================================================
// Se cambia en Ajustes y se guarda en la laptop (se recuerda al volver a abrir la app).

final ValueNotifier<bool> modoOscuro = ValueNotifier(false);

Future<void> cargarModoOscuro() async {
  try {
    final prefs = await SharedPreferences.getInstance();
    modoOscuro.value = prefs.getBool('modo_oscuro') ?? false;
  } catch (_) {}
}

Future<void> cambiarModoOscuro(bool valor) async {
  modoOscuro.value = valor;

  // Los colores fijos de las pantallas (adaptar) se leen al construirlas: se reconstruye todo.
  void marcar(Element e) {
    e.markNeedsBuild();
    e.visitChildren(marcar);
  }

  WidgetsBinding.instance.rootElement?.visitChildren(marcar);

  try {
    final prefs = await SharedPreferences.getInstance();
    await prefs.setBool('modo_oscuro', valor);
  } catch (_) {}
}

// Equivalente oscuro de los colores claros que usan las pantallas.
// En modo claro devuelve el mismo color, así el modo claro no cambia nada.
const Map<int, Color> _enOscuro = {
  0xFFFFFFFF: Color(0xFF1E2533), // tarjetas y paneles blancos
  0xFFF5F7FB: Color(0xFF121722), // fondo de las pantallas
  0xFFF5F7FA: Color(0xFF121722),
  0xFFF0F1F4: Color(0xFF161C28),
  0xFFE8ECF2: Color(0xFF2E3747), // bordes y divisores
  0xFFE2E8F0: Color(0xFF2E3747),
  0xFFD5DFEA: Color(0xFF34405A),
  0xFFEAF1FF: Color(0xFF243458), // fondos azules suaves
  0xFFE5ECFF: Color(0xFF243458),
  0xFFE0E0E0: Color(0xFF3A4352), // Colors.grey.shade300
  0xFF202A3C: Color(0xFFE6EAF2), // textos oscuros
  0xFF243447: Color(0xFFE6EAF2),
  0xFF243F60: Color(0xFF9DBCE8),
  0xFF555555: Color(0xFFB8C0CC),
  0xFF757575: Color(0xFFAAB2BF), // Colors.grey.shade600
  0xFF616161: Color(0xFFBBC2CD), // Colors.grey.shade700
};

Color adaptar(Color claro) {
  if (!modoOscuro.value) return claro;
  return _enOscuro[claro.toARGB32()] ?? claro;
}

// ==================================================
// TEMAS
// ==================================================

const _azulMaki = Color(0xFF356AE6);

ThemeData temaClaro() {
  return ThemeData(
    useMaterial3: true,
    colorScheme: ColorScheme.fromSeed(seedColor: _azulMaki),
    scaffoldBackgroundColor: const Color(0xFFF5F7FB),
    cardTheme: CardThemeData(
      color: Colors.white,
      elevation: 1,
      shape: RoundedRectangleBorder(
        borderRadius: BorderRadius.circular(16),
      ),
    ),
  );
}

ThemeData temaOscuro() {
  return ThemeData(
    useMaterial3: true,
    colorScheme: ColorScheme.fromSeed(
      seedColor: _azulMaki,
      brightness: Brightness.dark,
    ).copyWith(
      primary: const Color(0xFF7FA3F5),
      surface: const Color(0xFF1E2533),
    ),
    scaffoldBackgroundColor: const Color(0xFF121722),
    cardTheme: CardThemeData(
      color: const Color(0xFF1E2533),
      elevation: 1,
      shape: RoundedRectangleBorder(
        borderRadius: BorderRadius.circular(16),
      ),
    ),
  );
}
