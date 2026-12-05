import 'package:flutter/material.dart';

import '../theme/app_theme.dart';

class SettingsScreen extends StatelessWidget {
  const SettingsScreen({super.key});

  @override
  Widget build(BuildContext context) {
    return Padding(
      padding: const EdgeInsets.all(30),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          const Text(
            'Ajustes',
            style: TextStyle(fontSize: 26, fontWeight: FontWeight.bold),
          ),
          const SizedBox(height: 20),
          SizedBox(
            width: 460,
            child: Card(
              child: ValueListenableBuilder<bool>(
                valueListenable: modoOscuro,
                builder: (context, oscuro, _) {
                  return SwitchListTile(
                    secondary: Icon(
                      oscuro ? Icons.dark_mode : Icons.dark_mode_outlined,
                    ),
                    title: const Text('Modo noche'),
                    subtitle: const Text('Colores oscuros en toda la aplicación'),
                    value: oscuro,
                    onChanged: cambiarModoOscuro,
                  );
                },
              ),
            ),
          ),
          const SizedBox(height: 40),
          Center(
            child: ClipRRect(
              borderRadius: BorderRadius.circular(16),
              child: Image.asset(
                'assets/images/deus.jpeg',
                width: 180,
                fit: BoxFit.contain,
              ),
            ),
          ),
        ],
      ),
    );
  }
}
