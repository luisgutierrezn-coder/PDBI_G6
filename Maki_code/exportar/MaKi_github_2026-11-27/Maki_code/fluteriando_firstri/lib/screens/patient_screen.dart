
// ignore_for_file: unused_local_variable

import 'package:flutter/material.dart';
import '../models/patient.dart';
import '../services/database_service.dart';

class PatientsScreen extends StatefulWidget {
  final Function(Patient) onNewSession;
  final Function(Patient) onViewProgress;
  // Avisa a HomeScreen para soltar al paciente si estaba seleccionado.
  final Function(int patientId)? onPatientDeleted;

  const PatientsScreen({
    super.key,
    required this.onNewSession,
    required this.onViewProgress,
    this.onPatientDeleted,
  });

  @override
  State<PatientsScreen> createState() => _PatientsScreenState();
}

class _PatientsScreenState extends State<PatientsScreen> {
  final List<Patient> patients = [];
  bool _isLoading = true;
  String? loadError;

  int get _numFinalizados =>
      patients.where((p) => p.tratamientoFinalizado).length;

  @override
  void initState() {
    super.initState();
    _loadPatients();
  }

  // Cargar pacientes desde SQLite
  Future<void> _loadPatients() async {
    try {
      final records = await DatabaseService.instance.getPatients();

      // Primero los que siguen en tratamiento; los finalizados, al final.
      final loadedPatients = records
          .map((record) => Patient.fromMap(record))
          .toList()
        ..sort((a, b) {
          if (a.tratamientoFinalizado != b.tratamientoFinalizado) {
            return a.tratamientoFinalizado ? 1 : -1;
          }
          return a.nombre.toLowerCase().compareTo(b.nombre.toLowerCase());
        });

      if (!mounted) return;

      setState(() {
        patients
          ..clear()
          ..addAll(loadedPatients);

        _isLoading = false;
        loadError = null;
      });
    } catch (e) {
      if (!mounted) return;

      setState(() {
        _isLoading = false;
        loadError = "No se pudieron cargar los pacientes.";
      });

      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(
          content: Text('Error al cargar pacientes: $e'),
        ),
      );
    }
  }

  // Registrar un nuevo paciente
  Future<void> _showAddPatientDialog() async {
    final patient = await showDialog<Patient>(
      context: context,
      builder: (dialogContext) {
        return const _AddPatientDialog();
      },
    );

    if (!mounted || patient == null) return;

    try {
      final patientId =
          await DatabaseService.instance.insertPatient(
        name: patient.nombre,
        surname: patient.apellido,
        age: patient.edad,
        dni: patient.dni,
        fechaAcv: patient.fechaAcv,
        manoAcv: patient.manoAcv,
      );

      // Generar datos simulados para las pruebas.
      //await DatabaseService.instance.generateDemoProgress(
        //patientId,
      //);

      await _loadPatients();

      if (!mounted) return;

      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(
          content: Text('Paciente registrado correctamente'),
        ),
      );
    } catch (e) {
      if (!mounted) return;

      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(
          content: Text('Error al guardar el paciente: $e'),
        ),
      );
    }
  }
  // FORMATO DE FECHA
  String _formatDate(DateTime? date) {
    if (date == null) return 'No registrada';

    return '${date.day.toString().padLeft(2, '0')}/'
        '${date.month.toString().padLeft(2, '0')}/'
        '${date.year}';
  }

  void _avisar(String texto) {
    if (!mounted) return;
    ScaffoldMessenger.of(context).showSnackBar(
      SnackBar(content: Text(texto)),
    );
  }

  // --------------------------------------------------
  // FIN DEL TRATAMIENTO Y ELIMINACIÓN
  // --------------------------------------------------

  Future<void> _finalizarTratamiento(Patient patient) async {
    final ok = await showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: const Text('Finalizar tratamiento'),
        content: Text(
          '¿Marcar como finalizado el tratamiento de '
          '${patient.nombre} ${patient.apellido}?\n\n'
          'No se borra nada: sus sesiones y su progreso se conservan. '
          'Después podrás reabrirlo o eliminar al paciente.',
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.of(ctx).pop(false),
            child: const Text('Cancelar'),
          ),
          ElevatedButton(
            onPressed: () => Navigator.of(ctx).pop(true),
            child: const Text('Finalizar tratamiento'),
          ),
        ],
      ),
    );
    if (ok != true || patient.id == null) return;

    try {
      await DatabaseService.instance.finalizarTratamiento(patient.id!);
      await _loadPatients();
      _avisar('Tratamiento de ${patient.nombre} marcado como finalizado');
    } catch (e) {
      _avisar('No se pudo finalizar el tratamiento: $e');
    }
  }

  Future<void> _reabrirTratamiento(Patient patient) async {
    if (patient.id == null) return;
    try {
      await DatabaseService.instance.reabrirTratamiento(patient.id!);
      await _loadPatients();
      _avisar('Tratamiento de ${patient.nombre} reabierto');
    } catch (e) {
      _avisar('No se pudo reabrir el tratamiento: $e');
    }
  }

  // Texto con lo que se borraría ("3 sesiones, 12 ejercicios, ...").
  String _resumenDatos(Map<String, int> d) {
    String parte(int n, String uno, String varios) =>
        '$n ${n == 1 ? uno : varios}';
    return '${parte(d['sesiones'] ?? 0, 'sesión', 'sesiones')}, '
        '${parte(d['ejercicios'] ?? 0, 'resultado de ejercicio', 'resultados de ejercicios')} y '
        '${parte(d['calibraciones'] ?? 0, 'calibración EMG', 'calibraciones EMG')}';
  }

  Future<bool> _confirmarEliminacion({
    required String titulo,
    required String detalle,
  }) async {
    final ok = await showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        icon: const Icon(
          Icons.warning_amber_rounded,
          color: Colors.redAccent,
          size: 40,
        ),
        title: Text(titulo),
        content: Text(
          '$detalle\n\n'
          'Se borrará de forma permanente y no se puede deshacer. '
          'Si necesitas conservar su progreso, expórtalo antes.',
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.of(ctx).pop(false),
            child: const Text('Cancelar'),
          ),
          ElevatedButton(
            style: ElevatedButton.styleFrom(
              backgroundColor: Colors.redAccent,
              foregroundColor: Colors.white,
            ),
            onPressed: () => Navigator.of(ctx).pop(true),
            child: const Text('Eliminar definitivamente'),
          ),
        ],
      ),
    );
    return ok == true;
  }

  Future<void> _eliminarPaciente(Patient patient) async {
    if (patient.id == null || !patient.tratamientoFinalizado) return;

    try {
      final datos =
          await DatabaseService.instance.contarDatosPaciente(patient.id!);
      if (!mounted) return;

      final ok = await _confirmarEliminacion(
        titulo: 'Eliminar a ${patient.nombre} ${patient.apellido}',
        detalle: 'Se eliminará al paciente junto con '
            '${_resumenDatos(datos)}.',
      );
      if (!ok) return;

      final borrado =
          await DatabaseService.instance.deletePatient(patient.id!);
      if (!borrado) {
        _avisar('Solo se pueden eliminar pacientes con el tratamiento finalizado');
        return;
      }
      widget.onPatientDeleted?.call(patient.id!);
      await _loadPatients();
      _avisar('${patient.nombre} ${patient.apellido} fue eliminado');
    } catch (e) {
      _avisar('No se pudo eliminar al paciente: $e');
    }
  }

  Future<void> _eliminarFinalizados() async {
    final finalizados = patients
        .where((p) => p.tratamientoFinalizado && p.id != null)
        .toList();
    if (finalizados.isEmpty) return;

    try {
      final total = <String, int>{};
      for (final p in finalizados) {
        final d = await DatabaseService.instance.contarDatosPaciente(p.id!);
        d.forEach((k, v) => total[k] = (total[k] ?? 0) + v);
      }
      if (!mounted) return;

      final nombres = finalizados
          .map((p) => '• ${p.nombre} ${p.apellido}')
          .join('\n');
      final ok = await _confirmarEliminacion(
        titulo: finalizados.length == 1
            ? 'Eliminar 1 paciente finalizado'
            : 'Eliminar ${finalizados.length} pacientes finalizados',
        detalle: '$nombres\n\nJunto con ${_resumenDatos(total)}.',
      );
      if (!ok) return;

      var borrados = 0;
      for (final p in finalizados) {
        if (await DatabaseService.instance.deletePatient(p.id!)) {
          borrados++;
          widget.onPatientDeleted?.call(p.id!);
        }
      }
      await _loadPatients();
      _avisar(borrados == 1
          ? 'Se eliminó 1 paciente'
          : 'Se eliminaron $borrados pacientes');
    } catch (e) {
      await _loadPatients();
      _avisar('No se pudieron eliminar los pacientes: $e');
    }
  }

  // Estado del tratamiento bajo el nombre.
  Widget _estadoTratamiento(Patient patient) {
    final finalizado = patient.tratamientoFinalizado;
    final color = finalizado ? Colors.grey.shade700 : Colors.green.shade700;
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 3),
      decoration: BoxDecoration(
        color: color.withValues(alpha: 0.10),
        borderRadius: BorderRadius.circular(12),
      ),
      child: Text(
        finalizado
            ? 'Tratamiento finalizado el ${_formatDate(patient.fechaFinTratamiento)}'
            : 'En tratamiento',
        style: TextStyle(
          color: color,
          fontSize: 12,
          fontWeight: FontWeight.w600,
        ),
      ),
    );
  }

  Widget _menuPaciente(Patient patient) {
    return PopupMenuButton<String>(
      tooltip: 'Más opciones',
      onSelected: (opcion) {
        switch (opcion) {
          case 'finalizar':
            _finalizarTratamiento(patient);
          case 'reabrir':
            _reabrirTratamiento(patient);
          case 'eliminar':
            _eliminarPaciente(patient);
        }
      },
      itemBuilder: (context) => patient.tratamientoFinalizado
          ? const [
              PopupMenuItem(
                value: 'reabrir',
                child: ListTile(
                  leading: Icon(Icons.replay),
                  title: Text('Reabrir tratamiento'),
                ),
              ),
              PopupMenuItem(
                value: 'eliminar',
                child: ListTile(
                  leading: Icon(Icons.delete_forever, color: Colors.redAccent),
                  title: Text(
                    'Eliminar paciente',
                    style: TextStyle(color: Colors.redAccent),
                  ),
                ),
              ),
            ]
          : const [
              PopupMenuItem(
                value: 'finalizar',
                child: ListTile(
                  leading: Icon(Icons.task_alt),
                  title: Text('Finalizar tratamiento'),
                ),
              ),
            ],
    );
  }

  // LISTA DE PACIENTES
  Widget _buildPatientList() {
    if (_isLoading) {
      return const Center(
        child: CircularProgressIndicator(),
      );
    }

    if (loadError != null) {
      return Center(
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            const Icon(
              Icons.error_outline,
              size: 54,
              color: Colors.redAccent,
            ),
            const SizedBox(height: 12),
            Text(loadError!),
            const SizedBox(height: 12),
            ElevatedButton.icon(
              onPressed: _loadPatients,
              icon: const Icon(Icons.refresh),
              label: const Text('Reintentar'),
            ),
          ],
        ),
      );
    }

    if (patients.isEmpty) {
      return const Center(
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            Icon(
              Icons.people_outline,
              size: 64,
              color: Colors.grey,
            ),
            SizedBox(height: 12),
            Text(
              'No hay pacientes registrados',
              style: TextStyle(
                fontSize: 16,
                color: Colors.grey,
              ),
            ),
          ],
        ),
      );
    }

    return ListView.builder(
      itemCount: patients.length,
      itemBuilder: (context, index) {
        final patient = patients[index];
        final finalizado = patient.tratamientoFinalizado;

        return Card(
          margin: const EdgeInsets.only(bottom: 16),
          color: finalizado ? const Color(0xFFF0F1F4) : null,
          child: Padding(
            padding: const EdgeInsets.all(20),
            child: Row(
              children: [
                CircleAvatar(
                  radius: 26,
                  backgroundColor: finalizado ? Colors.grey.shade300 : null,
                  child: Icon(
                    finalizado ? Icons.task_alt : Icons.person,
                    color: finalizado ? Colors.grey.shade700 : null,
                  ),
                ),

                const SizedBox(width: 20),

                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(
                        '${patient.nombre} ${patient.apellido}',
                        style: const TextStyle(
                          fontSize: 17,
                          fontWeight: FontWeight.bold,
                        ),
                      ),

                      const SizedBox(height: 6),

                      _estadoTratamiento(patient),

                      const SizedBox(height: 8),

                      Text('DNI: ${patient.dni}'),
                      Text('Edad: ${patient.edad} años'),
                      Text(
                        'Fecha del ACV: ${_formatDate(patient.fechaAcv)}',
                      ),
                      Text('Mano afectada: ${patient.manoAcv}'),
                    ],
                  ),
                ),

                const SizedBox(width: 16),

                ElevatedButton.icon(
                  onPressed: () {
                    widget.onNewSession(patient);
                  },
                  icon: const Icon(Icons.person_add_alt_1),
                  label: const Text('Seleccionar paciente'),
                ),

                const SizedBox(width: 4),

                _menuPaciente(patient),
              ],
            ),
          ),
        );
      },
    );
  }

  // INTERFAZ PRINCIPAL
  @override
  Widget build(BuildContext context) {
    return Scaffold(
      backgroundColor: const Color(0xFFF5F7FB),
      body: Padding(
        padding: const EdgeInsets.all(32),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              mainAxisAlignment: MainAxisAlignment.spaceBetween,
              children: [
                const Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      'Pacientes',
                      style: TextStyle(
                        fontSize: 28,
                        fontWeight: FontWeight.bold,
                      ),
                    ),
                    SizedBox(height: 6),
                    Text(
                      'Registro y gestión de pacientes',
                      style: TextStyle(color: Colors.grey),
                    ),
                  ],
                ),

                Row(
                  children: [
                    if (_numFinalizados > 0) ...[
                      OutlinedButton.icon(
                        style: OutlinedButton.styleFrom(
                          foregroundColor: Colors.redAccent,
                          side: const BorderSide(color: Colors.redAccent),
                        ),
                        onPressed: _isLoading ? null : _eliminarFinalizados,
                        icon: const Icon(Icons.delete_sweep_outlined),
                        label: Text('Eliminar finalizados ($_numFinalizados)'),
                      ),
                      const SizedBox(width: 12),
                    ],
                    ElevatedButton.icon(
                      onPressed: _isLoading || loadError != null
                          ? null
                          : _showAddPatientDialog,
                      icon: const Icon(Icons.person_add),
                      label: const Text('Agregar paciente'),
                    ),
                  ],
                ),
              ],
            ),

            const SizedBox(height: 28),

            Expanded(
              child: _buildPatientList(),
            ),
          ],
        ),
      ),
    );
  }
}
// Formulario para agregar pacientes

class _AddPatientDialog extends StatefulWidget {
  const _AddPatientDialog();

  @override
  State<_AddPatientDialog> createState() =>
      _AddPatientDialogState();
}

class _AddPatientDialogState extends State<_AddPatientDialog> {
  final _formKey = GlobalKey<FormState>();
  

  final _nombreController = TextEditingController();
  final _apellidoController = TextEditingController();
  final _edadController = TextEditingController();
  final _dniController = TextEditingController();

  DateTime? _fechaAcv;
  String? _manoAcv;

  Future<void> _seleccionarFechaAcv() async {
    final fecha = await showDatePicker(
      context: context,
      initialDate: DateTime.now(),
      firstDate: DateTime(1900),
      lastDate: DateTime.now(),
      helpText: 'Seleccionar fecha del ACV',
    );

    if (fecha != null) {
      setState(() {
        _fechaAcv = fecha;
      });
    }
  }

  void _guardarPaciente() {
    if (!_formKey.currentState!.validate()) return;

    final patient = Patient(
      nombre: _nombreController.text.trim(),
      apellido: _apellidoController.text.trim(),
      edad: int.parse(_edadController.text.trim()),
      dni: _dniController.text.trim().isEmpty
          ? null
          : _dniController.text.trim(),
      fechaAcv: _fechaAcv,
      manoAcv: _manoAcv,
    );

    Navigator.of(context).pop(patient);
  }

  @override
  void dispose() {
    _nombreController.dispose();
    _apellidoController.dispose();
    _edadController.dispose();
    super.dispose();
    _dniController.dispose();
  }

  @override
  Widget build(BuildContext context) {
    return AlertDialog(
      title: const Text('Agregar paciente'),
      content: Form(
        key: _formKey,
        child: SizedBox(
          width: 350,
          child: Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              TextFormField(
                controller: _nombreController,
                decoration: const InputDecoration(
                  labelText: 'Nombre',
                  border: OutlineInputBorder(),
                ),
                validator: (value) {
                  if (value == null || value.trim().isEmpty) {
                    return 'Ingresa el nombre';
                  }
                  return null;
                },
              ),

              const SizedBox(height: 15),

              TextFormField(
                controller: _apellidoController,
                decoration: const InputDecoration(
                  labelText: 'Apellido',
                  border: OutlineInputBorder(),
                ),
                validator: (value) {
                  if (value == null || value.trim().isEmpty) {
                    return 'Ingresa el apellido';
                  }
                  return null;
                },
              ),

              const SizedBox(height: 15),

              TextFormField(
                controller: _edadController,
                keyboardType: TextInputType.number,
                decoration: const InputDecoration(
                  labelText: 'Edad',
                  border: OutlineInputBorder(),
                ),
                validator: (value) {
                  final age = int.tryParse(value ?? '');

                  if (age == null || age <= 0 || age > 120) {
                    return 'Ingresa una edad válida';
                  }

                  return null;
                },
              ),

              const SizedBox(height: 15),

              TextFormField(
                controller: _dniController,
                decoration: const InputDecoration(
                  labelText: 'DNI (opcional)',
                  border: OutlineInputBorder(),
                ),
              ),

              const SizedBox(height: 15),

              // Fecha del ACV
              InkWell(
                onTap: _seleccionarFechaAcv,
                child: InputDecorator(
                  decoration: const InputDecoration(
                    labelText: 'Fecha del ACV (opcional)',
                    border: OutlineInputBorder(),
                    suffixIcon: Icon(Icons.calendar_today),
                  ),
                  child: Text(
                    _fechaAcv == null
                        ? 'Seleccionar fecha'
                        : '${_fechaAcv!.day.toString().padLeft(2, '0')}/'
                          '${_fechaAcv!.month.toString().padLeft(2, '0')}/'
                          '${_fechaAcv!.year}',
                  ),
                ),
              ),

              const SizedBox(height: 15),

              // Mano afectada
              DropdownButtonFormField<String>(
                value: _manoAcv,
                decoration: const InputDecoration(
                  labelText: 'Mano afectada (opcional)',
                  border: OutlineInputBorder(),
                ),
                items: const [
                  DropdownMenuItem(
                    value: 'izquierda',
                    child: Text('Izquierda'),
                  ),
                  DropdownMenuItem(
                    value: 'derecha',
                    child: Text('Derecha'),
                  ),
                  DropdownMenuItem(
                    value: 'ambas',
                    child: Text('Ambas'),
                  ),
                ],
                onChanged: (value) {
                  setState(() {
                    _manoAcv = value;
                  });
                },
              ),
            ],
          ),
        ),
      ),
      actions: [
        TextButton(
          onPressed: () => Navigator.of(context).pop(),
          child: const Text('Salir'),
        ),

        ElevatedButton(
          onPressed: _guardarPaciente,
          child: const Text('Guardar'),
        ),
      ],
    );
  }
}
