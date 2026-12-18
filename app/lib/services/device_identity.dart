import 'package:shared_preferences/shared_preferences.dart';

import 'id_generator.dart';

/// An opaque, app-generated installation id used to scope synced scan records
/// on the backend. It contains no personal information and is not a secret.
class DeviceIdentity {
  DeviceIdentity({SharedPreferences? preferences}) : _preferences = preferences;

  static const String storageKey = 'backend_device_id';

  static final RegExp _validId = RegExp(r'^[A-Za-z0-9_-]{8,64}$');

  SharedPreferences? _preferences;

  Future<String> getDeviceId() async {
    final preferences = _preferences ?? await SharedPreferences.getInstance();
    _preferences = preferences;
    final existing = preferences.getString(storageKey);
    if (existing != null && _validId.hasMatch(existing)) {
      return existing;
    }
    final generated = generateUuidV4();
    await preferences.setString(storageKey, generated);
    return generated;
  }
}
