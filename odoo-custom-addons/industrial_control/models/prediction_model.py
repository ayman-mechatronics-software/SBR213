import json
import random
from datetime import timedelta

from odoo import _, api, fields, models
from odoo.exceptions import UserError

from ..tools import stats
from .machine_history import FEATURES

# Conditions to use the trained model instead of the statistical one.
MIN_TRAIN_ROWS, MIN_TRAIN_FAILURES, MIN_TEST_FAILURES = 150, 25, 10
MIN_AUC = 0.65


class IndustrialPredictionModel(models.Model):
    """Report of one training: what was compared, on which data, and what was decided."""
    _name = 'industrial.prediction.model'
    _description = 'Failure Prediction Model'
    _order = 'id desc'

    name = fields.Char(required=True, readonly=True)
    company_id = fields.Many2one('res.company', required=True, readonly=True, default=lambda self: self.env.company)
    active_model = fields.Boolean('In Use', readonly=True)
    is_demo = fields.Boolean('Trained on Demonstration Data', readonly=True)
    method = fields.Char('Validation Method', readonly=True)
    split_date = fields.Date('Test Period From', readonly=True)
    train_rows = fields.Integer('Training Machine-Days', readonly=True)
    train_failures = fields.Integer('Failures in Training', readonly=True)
    test_rows = fields.Integer('Test Machine-Days', readonly=True)
    test_failures = fields.Integer('Failures in Test', readonly=True)
    decision = fields.Text(readonly=True)
    limits = fields.Text('Assumptions and Limits', readonly=True)
    parameters = fields.Text(readonly=True)
    score_ids = fields.One2many('industrial.prediction.score', 'model_id', 'Comparison', readonly=True)
    weight_ids = fields.One2many('industrial.prediction.weight', 'model_id', 'Feature Weights', readonly=True)

    @api.model
    def _feature_labels(self):
        return dict(zip(FEATURES, (
            _("run hours since the last failure or service"), _("failures in the last 14 days"),
            _("measured condition, share of the critical limit"), _("recent change of the measured condition"),
            _("speed loss over the last 3 days"))))

    @api.model
    def action_train(self):
        if not self.env.user.has_group('industrial_eam.group_maintenance_manager'):
            raise UserError(_("Only a maintenance manager can train the model."))
        model = self.sudo()._train()
        self.env['industrial.health.snapshot'].sudo()._refresh()
        return {'type': 'ir.actions.act_window', 'name': _("Prediction Model"), 'res_model': self._name, 'view_mode': 'form', 'res_id': model.id}

    @api.model
    def _train(self, histories=None):
        History = self.env['industrial.machine.history']
        histories = histories or History._load()
        rows = History._get_dataset(histories)
        dates = sorted({row['date'] for row in rows})
        if len(dates) < 20:
            raise UserError(_("At least 20 production days after a first period of 14 days are needed to train and test a model."))
        split = dates[int(len(dates) * 0.7)]
        train = [row for row in rows if row['date'] < split]
        test = [row for row in rows if row['date'] >= split]
        candidates = self._compare(histories, train, test, split)
        report = {row['key']: row for row in candidates}
        trained, baseline = report['logistic'], min((report['rate'], report['life']), key=lambda r: r['brier'])
        train_failures, test_failures = sum(r['label'] for r in train), sum(r['label'] for r in test)
        reasons = []
        if len(train) < MIN_TRAIN_ROWS or train_failures < MIN_TRAIN_FAILURES or test_failures < MIN_TEST_FAILURES:
            reasons.append(_("not enough data (%(rows)d machine-days and %(train)d failures to train, %(test)d failures to test)",
                             rows=len(train), train=train_failures, test=test_failures))
        if (trained['auc'] or 0.0) < MIN_AUC:
            reasons.append(_("AUC %(auc).2f below %(min).2f", auc=trained['auc'] or 0.0, min=MIN_AUC))
        low = self._skill_interval(trained['probabilities'], baseline['probabilities'], [r['label'] for r in test])[0]
        if low <= 0:
            reasons.append(_("its advantage over the best simple method is not significant"))
        accepted = not reasons
        final = stats.logistic_fit([r['features'] for r in rows], [r['label'] for r in rows]) if train_failures else None
        self.search([('company_id', '=', self.env.company.id), ('active_model', '=', True)]).write({'active_model': False})
        demo = bool(self.env['ir.config_parameter'].sudo().get_param('industrial.demonstration_data'))
        labels = self._feature_labels()
        return self.create({
            'name': _("Training of %s", fields.Date.context_today(self)), 'active_model': accepted, 'is_demo': demo,
            'method': _("Chronological split: trained on the first 70 %% of the days, tested on the last 30 %% (from %s), never seen in training.", split),
            'split_date': split, 'train_rows': len(train), 'train_failures': train_failures,
            'test_rows': len(test), 'test_failures': test_failures,
            'decision': _("The trained model is used: it beats the simple methods on the test period.") if accepted
            else _("The trained model is not used: %s. The statistical life model of each machine is used instead.", "; ".join(reasons)),
            'limits': (_("DEMONSTRATION DATA: these scores measure how well the method finds the patterns of a simulated factory. "
                         "They say nothing about a real plant.\n") if demo else '') + _(
                "The model predicts whether a machine breaks down on its next production day. It pools all machines, assumes "
                "that the past regime continues and shows associations, not causes. Train it again after a change of machine, "
                "product or maintenance policy."),
            'parameters': json.dumps(final),
            'weight_ids': [fields.Command.create({'name': labels[name], 'weight': weight})
                           for name, weight in zip(FEATURES, final['weights'][1:])] if final else [],
            'score_ids': [fields.Command.create({
                'name': row['name'], 'brier': row['brier'], 'log_loss': row['log_loss'], 'auc': row['auc'] or 0.0,
                'precision_top': row['precision_top']}) for row in candidates]})

    @api.model
    def _compare(self, histories, train, test, split):
        """Score each candidate on the test period with parameters learned before it."""
        labels = [row['label'] for row in test]
        rate = (sum(row['label'] for row in train) + 1) / (len(train) + 2)
        by_machine, lives = {}, {}
        History = self.env['industrial.machine.history']
        earlier = History._load(date_to=split - timedelta(days=1))
        for workcenter in histories:
            rows = [row for row in train if row['workcenter'] == workcenter.id]
            # Shrunk toward the plant rate: a machine without failure is not perfect.
            by_machine[workcenter.id] = (sum(r['label'] for r in rows) + 10 * rate) / (len(rows) + 10)
            lives[workcenter.id] = History._get_life(earlier[workcenter])
        logistic = stats.logistic_fit([r['features'] for r in train], [r['label'] for r in train])
        candidates = [
            ('rate', _("Average failure rate of each machine (baseline)"), [by_machine[r['workcenter']] for r in test]),
            ('life', _("Statistical life model (exponential or Weibull)"), [
                stats.failure_probability(r['age'], r['run'] or 1.0, lives[r['workcenter']]['beta'], lives[r['workcenter']]['eta'])
                if lives[r['workcenter']]['model'] != 'none' else by_machine[r['workcenter']] for r in test]),
            ('logistic', _("Trained model (logistic regression)"), [stats.logistic_predict(logistic, r['features']) for r in test]),
        ]
        result = []
        for key, name, probabilities in candidates:
            top = sorted(zip(probabilities, labels), key=lambda item: -item[0])[:max(len(labels) // 10, 1)]
            result.append({'key': key, 'name': name, 'probabilities': probabilities, 'brier': stats.brier(probabilities, labels),
                           'log_loss': stats.log_loss(probabilities, labels), 'auc': stats.auc(probabilities, labels),
                           'precision_top': 100.0 * sum(label for _p, label in top) / len(top)})
        return result

    @api.model
    def _skill_interval(self, probabilities, reference, labels, samples=400):
        """90 % bootstrap interval of the Brier gain over the reference (fixed seed)."""
        gains = [(q - y) ** 2 - (p - y) ** 2 for p, q, y in zip(probabilities, reference, labels)]
        generator = random.Random(17)
        means = sorted(sum(generator.choices(gains, k=len(gains))) / len(gains) for _sample in range(samples))
        return means[int(samples * 0.05)], means[int(samples * 0.95) - 1]

    @api.model
    def _cron_train(self):
        for company in self.env['res.company'].search([]):
            try:
                self.with_company(company)._train()
            except UserError:
                continue  # not enough history yet: the statistical model stays in use


class IndustrialPredictionScore(models.Model):
    _name = 'industrial.prediction.score'
    _description = 'Prediction Method Score'

    model_id = fields.Many2one('industrial.prediction.model', required=True, ondelete='cascade')
    name = fields.Char('Method')
    brier = fields.Float('Brier Score', digits=(16, 4), help="Mean squared error of the probability. Lower is better.")
    log_loss = fields.Float('Log Loss', digits=(16, 4), help="Lower is better.")
    auc = fields.Float('AUC', digits=(16, 3), help="0.5 = chance, 1 = perfect ranking.")
    precision_top = fields.Float('Failures Among the 10 % Highest Risks (%)', digits=(16, 1))


class IndustrialPredictionWeight(models.Model):
    _name = 'industrial.prediction.weight'
    _description = 'Prediction Feature Weight'

    model_id = fields.Many2one('industrial.prediction.model', required=True, ondelete='cascade')
    name = fields.Char('Feature')
    weight = fields.Float('Standardised Weight', digits=(16, 3), help="Effect on the log-odds of one standard deviation.")
