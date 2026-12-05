import 'dart:convert';
import 'dart:math';

import 'package:supabase_flutter/supabase_flutter.dart';

// Los datos se guardan en Supabase (la nube). Las tablas están en
// supabase/esquema.sql y cada terapeuta solo ve a sus pacientes (RLS).
// Las funciones son las mismas que con SQLite, así las pantallas no cambian.
class DatabaseService {
  DatabaseService._();

  static final DatabaseService instance = DatabaseService._();

  SupabaseClient get _db => Supabase.instance.client;

  Future<int> _insertar(String tabla, Map<String, dynamic> fila) async {
    final r = await _db.from(tabla).insert(fila).select('id').single();
    return (r['id'] as num).toInt();
  }

  // REGISTRAR PACIENTES
  Future<int> insertPatient({
    required String name,
    required String surname,
    required int age,
    String? dni,
    DateTime? fechaAcv,
    String? manoAcv,
  }) async {
    return _insertar('patients', {
      'name': name,
      'surname': surname,
      'age': age,
      'registration_date': DateTime.now().toIso8601String(),
      'dni': dni,
      'fecha_acv': fechaAcv?.toIso8601String(),
      'mano_acv': manoAcv,
    });
  }

  // OBTENER PACIENTES
  Future<List<Map<String, dynamic>>> getPatients() async {
    return await _db.from('patients').select().order('name', ascending: true);
  }

  // FIN DEL TRATAMIENTO
  // Marca (o desmarca) el tratamiento del paciente como finalizado.
  // No borra nada: solo así se habilita la opción de eliminarlo.
  Future<int> finalizarTratamiento(int patientId) async {
    final r = await _db
        .from('patients')
        .update({'fecha_fin_tratamiento': DateTime.now().toIso8601String()})
        .eq('id', patientId)
        .select('id');
    return r.length;
  }

  Future<int> reabrirTratamiento(int patientId) async {
    final r = await _db
        .from('patients')
        .update({'fecha_fin_tratamiento': null})
        .eq('id', patientId)
        .select('id');
    return r.length;
  }

  // Cuánto se borraría junto con el paciente (para avisar antes de borrar).
  Future<Map<String, int>> contarDatosPaciente(int patientId) async {
    Future<int> contar(String tabla) async {
      final r = await _db.from(tabla).select('id').eq('patient_id', patientId);
      return r.length;
    }

    return {
      'sesiones': await contar('therapy_sessions'),
      'ejercicios': await contar('sessions'),
      'calibraciones': await contar('emg_calibrations'),
    };
  }

  // ELIMINAR PACIENTE
  // Borra al paciente y todo lo suyo (sesiones, ejercicios, calibraciones
  // EMG y mediciones: las tablas lo borran en cascada). Solo si su
  // tratamiento está finalizado.
  Future<bool> deletePatient(int patientId) async {
    final filas = await _db
        .from('patients')
        .select('fecha_fin_tratamiento')
        .eq('id', patientId);
    if (filas.isEmpty || filas.first['fecha_fin_tratamiento'] == null) {
      return false;
    }

    await _db.from('patients').delete().eq('id', patientId);
    return true;
  }

  // REGISTRAR UNA SESIÓN

  Future<int> insertSession({
    required int patientId,
    required double maxStrengthN,
    required double baselineStrengthN,
    required double pinchIndependence,
    required double wristRom,
    DateTime? sessionDate,
  }) async {
    final strengthPercent = baselineStrengthN > 0
        ? (maxStrengthN / baselineStrengthN) * 100
        : 0.0;

    return _insertar('sessions', {
      'patient_id': patientId,
      'session_date': (sessionDate ?? DateTime.now()).toIso8601String(),
      'max_strength_n': maxStrengthN,
      'baseline_strength_n': baselineStrengthN,
      'max_strength_percent': strengthPercent,
      'pinch_independence_percent': pinchIndependence,
      'wrist_rom_degrees': wristRom,
    });
  }

  // REGISTRAR UNA SESIÓN DE TERAPIA (CONJUNTO DE EJERCICIOS)

  Future<int> insertTherapySession({
    required int patientId,
    required List<String> exercises,
    String? cameraSource,
    DateTime? sessionDate,
  }) async {
    return _insertar('therapy_sessions', {
      'patient_id': patientId,
      'session_date': (sessionDate ?? DateTime.now()).toIso8601String(),
      'camera_source': cameraSource,
      'planned_exercises': jsonEncode(exercises),
    });
  }

  // CALIBRACIÓN DEL EMG (una fila por canal y sesión)

  Future<void> insertEmgCalibration({
    required int therapySessionId,
    required int patientId,
    required Map<String, Map<String, dynamic>> channels,
  }) async {
    final date = DateTime.now().toIso8601String();

    double? number(dynamic v) => v is num ? v.toDouble() : null;

    final filas = [
      for (final entry in channels.entries)
        {
          'therapy_session_id': therapySessionId,
          'patient_id': patientId,
          'calibration_date': date,
          'channel': entry.key,
          'rest_mv': number(entry.value['reposo_mv']),
          'threshold_mv': number(entry.value['umbral_mv']),
          'mvc_mv': number(entry.value['mvc_mv']),
          'mvc_times_rest': number(entry.value['mvc_veces_reposo']),
          'quality': entry.value['calidad']?.toString(),
        },
    ];

    if (filas.isNotEmpty) {
      await _db.from('emg_calibrations').insert(filas);
    }
  }

  Future<List<Map<String, dynamic>>> getEmgCalibrations(int patientId) async {
    return await _db
        .from('emg_calibrations')
        .select()
        .eq('patient_id', patientId)
        .order('calibration_date', ascending: true);
  }

  // Última calibración de cada canal (para comparar con la de hoy)
  Future<Map<String, Map<String, dynamic>>> getLastEmgCalibration(
    int patientId,
  ) async {
    final rows = await getEmgCalibrations(patientId);
    return {
      for (final row in rows) row['channel'] as String: row,
    };
  }

  Future<List<Map<String, dynamic>>> getTherapySessions(
    int patientId,
  ) async {
    return await _db
        .from('therapy_sessions')
        .select()
        .eq('patient_id', patientId)
        .order('session_date', ascending: true);
  }

  // REGISTRAR UNA SESIÓN REAL DE REHABILITACIÓN

  Future<int> insertExerciseSession({
    required int patientId,
    required Map<String, dynamic> result,
    int? therapySessionId,
  }) async {
    final summaryRaw = result['summary'];

    final summary = summaryRaw is Map
        ? Map<String, dynamic>.from(summaryRaw)
        : <String, dynamic>{};

    final validRepetitions = summary['valid_repetitions'] ?? 0;

    return _insertar('sessions', {
      'patient_id': patientId,
      'session_date': DateTime.now().toIso8601String(),
      'exercise': result['exercise'],
      'total_repetitions': result['total_repetitions'],
      'valid_repetitions': validRepetitions,
      'result_json': jsonEncode(result),
      'session_type': 'real',
      'therapy_session_id': therapySessionId,
    });
  }

  // Borra el resultado de un ejercicio (por ejemplo, al pulsar
  // "Reiniciar ejercicio" para repetir la medición).
  Future<int> deleteExerciseSession(int id) async {
    final r = await _db.from('sessions').delete().eq('id', id).select('id');
    return r.length;
  }

  Future<List<Map<String, dynamic>>> getRealSessions(
    int patientId,
  ) async {
    return await _db
        .from('sessions')
        .select()
        .eq('patient_id', patientId)
        .eq('session_type', 'real')
        .order('session_date', ascending: true);
  }

  // REGISTRAR MEDICIONES DE LOS DEDOS
  Future<void> insertFingerMeasurements({
    required int sessionId,
    required Map<String, double> measurements,
  }) async {
    if (measurements.isEmpty) return;

    await _db.from('finger_measurements').insert([
      for (final entry in measurements.entries)
        {
          'session_id': sessionId,
          'finger': entry.key,
          'rom_degrees': entry.value,
        },
    ]);
  }

  // OBTENER SESIONES DE UN PACIENTE
  Future<List<Map<String, dynamic>>> getSessions(int patientId) async {
    return await _db
        .from('sessions')
        .select()
        .eq('patient_id', patientId)
        .order('session_date', ascending: true);
  }

  // OBTENER MEDICIONES DE LOS DEDOS
  Future<List<Map<String, dynamic>>> getFingerMeasurements(
    int sessionId,
  ) async {
    return await _db
        .from('finger_measurements')
        .select()
        .eq('session_id', sessionId);
  }

  //Generacion de datos prueba

  Future<void> generateDemoProgress(int patientId) async {
    final random = Random();

    const baselineStrength = 20.0;

    // Generamos cinco sesiones de prueba.
    for (int i = 0; i < 5; i++) {
      // Valores que muestran una tendencia de progreso.
      final strengthPercent =
          (40 + i * 10 + random.nextInt(9) - 4).toDouble();

      final pinchIndependence =
          (35 + i * 11 + random.nextInt(9) - 4).toDouble();

      final wristRom =
          (20 + i * 9 + random.nextInt(7) - 3).toDouble();

      final maxStrength =
          baselineStrength * strengthPercent / 100;

      // Fecha de cada sesión: una semana de diferencia.
      final sessionDate = DateTime.now().subtract(
        Duration(days: (4 - i) * 7),
      );

      // Guardamos la sesión y obtenemos su ID.
      final sessionId = await insertSession(
        patientId: patientId,
        maxStrengthN: maxStrength,
        baselineStrengthN: baselineStrength,
        pinchIndependence: pinchIndependence,
        wristRom: wristRom,
        sessionDate: sessionDate,
      );

      // Mediciones simuladas para los cinco dedos.
      final fingerMeasurements = {
        'Pulgar': (25 + i * 10 + random.nextInt(9) - 4).toDouble(),
        'Índice': (30 + i * 9 + random.nextInt(9) - 4).toDouble(),
        'Medio': (35 + i * 8 + random.nextInt(9) - 4).toDouble(),
        'Anular': (28 + i * 9 + random.nextInt(9) - 4).toDouble(),
        'Meñique': (22 + i * 8 + random.nextInt(9) - 4).toDouble(),
      };

      await insertFingerMeasurements(
        sessionId: sessionId,
        measurements: fingerMeasurements,
      );
    }
  }

}
