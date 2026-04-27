/**
 * Stryker frontend mutation testing configuration.
 *
 * Targets the highest-impact code paths: API client, auth context,
 * notification bell (real-time polling), and the login/transfer pages
 * — anywhere a silent regression would actually hurt users.
 */
/** @type {import('@stryker-mutator/api/core').StrykerOptions} */
export default {
  packageManager: 'npm',
  reporters: ['html', 'clear-text', 'progress'],
  testRunner: 'jest',
  coverageAnalysis: 'perTest',
  jest: {
    projectType: 'create-react-app',
    configFile: 'package.json',
  },
  mutate: [
    'src/services/api.js',
    'src/context/AuthContext.js',
    'src/components/NotificationBell.js',
    'src/pages/LoginPage.js',
    'src/pages/TransferPage.js',
  ],
  thresholds: {
    high: 80,
    low: 60,
    break: 50,
  },
  htmlReporter: {
    fileName: 'reports/mutation/mutation.html',
  },
  timeoutMS: 30000,
  concurrency: 2,
};
