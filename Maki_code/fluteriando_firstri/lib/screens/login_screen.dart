import 'package:flutter/material.dart';
import 'package:supabase_flutter/supabase_flutter.dart';

import 'home_screen.dart';

// Muestra el inicio de sesión o la app, según haya un terapeuta conectado.
// La sesión queda guardada: al volver a abrir la app no pide la contraseña.
class AuthGate extends StatelessWidget {
  const AuthGate({super.key});

  @override
  Widget build(BuildContext context) {
    final auth = Supabase.instance.client.auth;

    return StreamBuilder<AuthState>(
      stream: auth.onAuthStateChange,
      builder: (context, _) {
        return auth.currentSession == null
            ? const LoginScreen()
            : const HomeScreen();
      },
    );
  }
}

class LoginScreen extends StatefulWidget {
  const LoginScreen({super.key});

  @override
  State<LoginScreen> createState() => _LoginScreenState();
}

class _LoginScreenState extends State<LoginScreen> {
  final _correo = TextEditingController();
  final _clave = TextEditingController();

  bool _cargando = false;
  String? _mensaje;

  @override
  void dispose() {
    _correo.dispose();
    _clave.dispose();
    super.dispose();
  }

  Future<void> _entrar({required bool nuevaCuenta}) async {
    final correo = _correo.text.trim();
    final clave = _clave.text;

    if (correo.isEmpty || clave.length < 6) {
      setState(() => _mensaje = 'Escribe el correo y una contraseña de al menos 6 caracteres.');
      return;
    }

    setState(() {
      _cargando = true;
      _mensaje = null;
    });

    final auth = Supabase.instance.client.auth;

    try {
      if (nuevaCuenta) {
        final r = await auth.signUp(email: correo, password: clave);
        if (r.session == null && mounted) {
          setState(() => _mensaje =
              'Cuenta creada. Revisa tu correo para confirmarla y luego entra.');
        }
      } else {
        await auth.signInWithPassword(email: correo, password: clave);
      }
    } on AuthException catch (e) {
      if (mounted) setState(() => _mensaje = _traducir(e.message));
    } catch (e) {
      if (mounted) {
        setState(() => _mensaje = 'No se pudo conectar con la nube. Revisa el internet.');
      }
    } finally {
      if (mounted) setState(() => _cargando = false);
    }
  }

  String _traducir(String mensaje) {
    final m = mensaje.toLowerCase();
    if (m.contains('invalid login')) return 'Correo o contraseña incorrectos.';
    if (m.contains('not confirmed')) return 'Falta confirmar la cuenta desde el correo.';
    if (m.contains('already registered')) return 'Ese correo ya tiene una cuenta: usa "Entrar".';
    return mensaje;
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      body: Center(
        child: SizedBox(
          width: 380,
          child: Card(
            child: Padding(
              padding: const EdgeInsets.all(24),
              child: Column(
                mainAxisSize: MainAxisSize.min,
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  Image.asset('assets/images/maki_logo.png', height: 56),
                  const SizedBox(height: 8),
                  const Text(
                    'MaKi',
                    textAlign: TextAlign.center,
                    style: TextStyle(
                      fontSize: 24,
                      fontWeight: FontWeight.bold,
                      color: Color(0xFF356AE6),
                    ),
                  ),
                  const Text(
                    'Inicia sesión como terapeuta',
                    textAlign: TextAlign.center,
                    style: TextStyle(color: Colors.grey),
                  ),
                  const SizedBox(height: 20),
                  TextField(
                    controller: _correo,
                    keyboardType: TextInputType.emailAddress,
                    decoration: const InputDecoration(
                      labelText: 'Correo',
                      border: OutlineInputBorder(),
                    ),
                  ),
                  const SizedBox(height: 12),
                  TextField(
                    controller: _clave,
                    obscureText: true,
                    onSubmitted: (_) => _entrar(nuevaCuenta: false),
                    decoration: const InputDecoration(
                      labelText: 'Contraseña',
                      border: OutlineInputBorder(),
                    ),
                  ),
                  if (_mensaje != null) ...[
                    const SizedBox(height: 12),
                    Text(_mensaje!, style: const TextStyle(color: Colors.red)),
                  ],
                  const SizedBox(height: 20),
                  FilledButton(
                    onPressed: _cargando ? null : () => _entrar(nuevaCuenta: false),
                    child: _cargando
                        ? const SizedBox(
                            height: 18,
                            width: 18,
                            child: CircularProgressIndicator(strokeWidth: 2),
                          )
                        : const Text('Entrar'),
                  ),
                  TextButton(
                    onPressed: _cargando ? null : () => _entrar(nuevaCuenta: true),
                    child: const Text('Crear cuenta'),
                  ),
                ],
              ),
            ),
          ),
        ),
      ),
    );
  }
}
