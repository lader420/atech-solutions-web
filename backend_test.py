import requests
import sys
import json
from datetime import datetime

class TechFixAPITester:
    def __init__(self, base_url="https://techfix-backend-k47a.onrender.com"):
        self.base_url = base_url
        self.token = None
        self.tests_run = 0
        self.tests_passed = 0
        self.test_results = []
        self.created_service_id = None
        self.created_order_id = None

    def log_test(self, name, success, details=""):
        """Log test result"""
        self.tests_run += 1
        if success:
            self.tests_passed += 1
            print(f"✅ {name} - PASSED")
        else:
            print(f"❌ {name} - FAILED: {details}")
        
        self.test_results.append({
            "test": name,
            "success": success,
            "details": details
        })

    def run_test(self, name, method, endpoint, expected_status, data=None, headers=None):
        """Run a single API test"""
        url = f"{self.base_url}/api/{endpoint}"
        test_headers = {'Content-Type': 'application/json'}
        
        if self.token:
            test_headers['Authorization'] = f'Bearer {self.token}'
        
        if headers:
            test_headers.update(headers)

        try:
            if method == 'GET':
                response = requests.get(url, headers=test_headers, timeout=10)
            elif method == 'POST':
                response = requests.post(url, json=data, headers=test_headers, timeout=10)
            elif method == 'PUT':
                response = requests.put(url, json=data, headers=test_headers, timeout=10)
            elif method == 'DELETE':
                response = requests.delete(url, headers=test_headers, timeout=10)

            success = response.status_code == expected_status
            details = f"Status: {response.status_code}"
            
            if not success:
                details += f" (Expected: {expected_status})"
                try:
                    error_data = response.json()
                    details += f" - {error_data.get('detail', 'Unknown error')}"
                except:
                    details += f" - {response.text[:100]}"

            self.log_test(name, success, details)
            
            if success:
                try:
                    return response.json()
                except:
                    return {}
            return None

        except Exception as e:
            self.log_test(name, False, f"Exception: {str(e)}")
            return None

    def test_auth_register(self):
        """Test user registration"""
        test_user = {
            "email": f"test_{datetime.now().strftime('%H%M%S')}@techfix.com",
            "password": "TestPass123!",
            "name": "Test Admin User"
        }
        
        response = self.run_test(
            "User Registration",
            "POST",
            "auth/register",
            200,
            data=test_user
        )
        
        if response and 'token' in response:
            self.token = response['token']
            return True
        return False

    def test_auth_login(self):
        """Test user login with existing user"""
        # First register a user
        test_user = {
            "email": f"login_test_{datetime.now().strftime('%H%M%S')}@techfix.com",
            "password": "TestPass123!",
            "name": "Login Test User"
        }
        
        # Register
        reg_response = self.run_test(
            "Register for Login Test",
            "POST",
            "auth/register",
            200,
            data=test_user
        )
        
        if not reg_response:
            return False
            
        # Now test login
        login_data = {
            "email": test_user["email"],
            "password": test_user["password"]
        }
        
        response = self.run_test(
            "User Login",
            "POST",
            "auth/login",
            200,
            data=login_data
        )
        
        return response is not None

    def test_auth_me(self):
        """Test get current user"""
        if not self.token:
            self.log_test("Get Current User", False, "No token available")
            return False
            
        response = self.run_test(
            "Get Current User",
            "GET",
            "auth/me",
            200
        )
        
        return response is not None

    def test_services_crud(self):
        """Test services CRUD operations"""
        if not self.token:
            self.log_test("Services CRUD", False, "No token available")
            return False
        
        # Create service
        service_data = {
            "name": "Test Maintenance Service",
            "category": "preventive",
            "description": "Test service for automated testing",
            "pathologies": ["Test issue 1", "Test issue 2"],
            "supplies": ["Test supply 1", "Test supply 2"],
            "base_price": 85.0,
            "warranty_days": 30
        }
        
        create_response = self.run_test(
            "Create Service",
            "POST",
            "services",
            200,
            data=service_data
        )
        
        if not create_response or 'service_id' not in create_response:
            return False
            
        self.created_service_id = create_response['service_id']
        
        # Get all services
        self.run_test(
            "Get All Services",
            "GET",
            "services",
            200
        )
        
        # Get specific service
        self.run_test(
            f"Get Service by ID",
            "GET",
            f"services/{self.created_service_id}",
            200
        )
        
        # Update service
        update_data = {
            "name": "Updated Test Service",
            "category": "hardware",
            "description": "Updated test service description",
            "pathologies": ["Updated issue"],
            "supplies": ["Updated supply"],
            "base_price": 95.0,
            "warranty_days": 45
        }
        
        self.run_test(
            "Update Service",
            "PUT",
            f"services/{self.created_service_id}",
            200,
            data=update_data
        )
        
        # Delete service
        self.run_test(
            "Delete Service",
            "DELETE",
            f"services/{self.created_service_id}",
            200
        )
        
        return True

    def test_orders_crud(self):
        """Test orders CRUD operations"""
        if not self.token:
            self.log_test("Orders CRUD", False, "No token available")
            return False
        
        # First create a service for the order
        service_data = {
            "name": "Order Test Service",
            "category": "hardware",
            "description": "Service for order testing",
            "pathologies": [],
            "supplies": [],
            "base_price": 100.0,
            "warranty_days": 30
        }
        
        service_response = self.run_test(
            "Create Service for Order",
            "POST",
            "services",
            200,
            data=service_data
        )
        
        if not service_response:
            return False
            
        service_id = service_response['service_id']
        
        # Create order
        order_data = {
            "client": {
                "name": "Test Client",
                "phone": "+52 55 1234 5678",
                "email": "testclient@example.com"
            },
            "equipment": {
                "type": "Laptop",
                "brand": "Dell",
                "model": "Inspiron 15",
                "serial": "TEST123456",
                "aesthetic_condition": "Good condition"
            },
            "accessories": ["Charger", "Mouse"],
            "services": [service_id],
            "reported_issue": "Computer won't start",
            "estimated_cost": 100.0,
            "advance_payment": 50.0
        }
        
        create_response = self.run_test(
            "Create Order",
            "POST",
            "orders",
            200,
            data=order_data
        )
        
        if not create_response or 'order_id' not in create_response:
            return False
            
        self.created_order_id = create_response['order_id']
        
        # Get all orders
        self.run_test(
            "Get All Orders",
            "GET",
            "orders",
            200
        )
        
        # Get specific order
        self.run_test(
            "Get Order by ID",
            "GET",
            f"orders/{self.created_order_id}",
            200
        )
        
        # Update order status
        update_data = {
            "status": "diagnosis",
            "technical_notes": "Starting diagnostic process"
        }
        
        self.run_test(
            "Update Order Status",
            "PUT",
            f"orders/{self.created_order_id}",
            200,
            data=update_data
        )
        
        # Add log entry
        self.run_test(
            "Add Order Log",
            "POST",
            f"orders/{self.created_order_id}/log?notes=Test log entry",
            200
        )
        
        return True

    def test_public_tracking(self):
        """Test public tracking endpoint"""
        if not self.created_order_id:
            self.log_test("Public Tracking", False, "No order ID available")
            return False
            
        # Test tracking without auth
        old_token = self.token
        self.token = None
        
        response = self.run_test(
            "Public Order Tracking",
            "GET",
            f"track/{self.created_order_id}",
            200
        )
        
        self.token = old_token
        return response is not None

    def test_dashboard_stats(self):
        """Test dashboard statistics"""
        if not self.token:
            self.log_test("Dashboard Stats", False, "No token available")
            return False
            
        response = self.run_test(
            "Get Dashboard Stats",
            "GET",
            "stats",
            200
        )
        
        return response is not None

    def test_order_statuses(self):
        """Test get order statuses"""
        response = self.run_test(
            "Get Order Statuses",
            "GET",
            "statuses",
            200
        )
        
        return response is not None

    def run_all_tests(self):
        """Run all API tests"""
        print("🚀 Starting TechFix Pro API Tests")
        print("=" * 50)
        
        # Authentication tests
        print("\n📋 Testing Authentication...")
        if not self.test_auth_register():
            print("❌ Registration failed, stopping tests")
            return False
            
        self.test_auth_login()
        self.test_auth_me()
        
        # Services tests
        print("\n🔧 Testing Services...")
        self.test_services_crud()
        
        # Orders tests  
        print("\n📦 Testing Orders...")
        self.test_orders_crud()
        
        # Public endpoints
        print("\n🌐 Testing Public Endpoints...")
        self.test_public_tracking()
        self.test_order_statuses()
        
        # Dashboard
        print("\n📊 Testing Dashboard...")
        self.test_dashboard_stats()
        
        # Print results
        print("\n" + "=" * 50)
        print(f"📊 Test Results: {self.tests_passed}/{self.tests_run} passed")
        
        if self.tests_passed == self.tests_run:
            print("🎉 All tests passed!")
            return True
        else:
            print(f"⚠️  {self.tests_run - self.tests_passed} tests failed")
            return False

def main():
    tester = TechFixAPITester()
    success = tester.run_all_tests()
    
    # Save detailed results
    results = {
        "timestamp": datetime.now().isoformat(),
        "total_tests": tester.tests_run,
        "passed_tests": tester.tests_passed,
        "success_rate": (tester.tests_passed / tester.tests_run * 100) if tester.tests_run > 0 else 0,
        "test_details": tester.test_results
    }
    
    with open('/app/backend_test_results.json', 'w') as f:
        json.dump(results, f, indent=2)
    
    return 0 if success else 1

if __name__ == "__main__":
    sys.exit(main())